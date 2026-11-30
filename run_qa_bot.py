#!/usr/bin/env python3
"""
Godot 4 Cross-Device Automated QA Playtest Bot (Generic Reusable Orchestrator)
==============================================================================
Reads `qa_config.json` (fallback: `qa_config.example.json`) + `devices.json`
and executes your Godot 4 QA runner across PC, Tablet, Foldable/Duo, and
iPhone Portrait/Landscape Dynamic Island resolutions.

Outputs into `qa_bot_reports/latest/`:
  - index.html          Offline interactive visual triage dashboard
  - AI_FIX_HANDOFF.md   Cross-AI fix handoff spec (Claude Code / Codex / Cursor / Gemini)
  - SUMMARY.md          Markdown summary
  - issues.json         Deduplicated structured issues
  - screenshots_annotated/  PNGs with cyan Dynamic Island overlays & red bug boxes

Usage:
  python3 run_qa_bot.py                      # Single full pass (12 devices, real screenshots)
  python3 run_qa_bot.py --quick              # Fast 5 representative devices
  python3 run_qa_bot.py --soak               # Continuous runs until stopped (new seed every cycle)
  python3 run_qa_bot.py --headless           # Fast CI headless mode (no GUI windows)
  python3 run_qa_bot.py --config=my_game.json
"""

from __future__ import annotations

import datetime
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

try:
    from PIL import Image, ImageDraw
except ImportError:
    Image = None
    ImageDraw = None

BOT_ROOT = Path(__file__).resolve().parent
DEVICES_JSON = BOT_ROOT / "devices.json"
REPORTS_ROOT = BOT_ROOT / "qa_bot_reports"

sys.path.insert(0, str(BOT_ROOT))
try:
    from narrative_audit import run_narrative_audit
except ImportError:
    run_narrative_audit = None

BENIGN_ERROR_PATTERNS = (
    "ObjectDB instances were leaked",
    "resources still in use at exit",
    "RID allocations of type",
    "RIDs of type",
    "Unable to open Android",
)


def parse_args(argv: list[str]) -> dict:
    opts = {
        "config": str(BOT_ROOT / ("qa_config.json" if (BOT_ROOT / "qa_config.json").exists() else "qa_config.example.json")),
        "quick": False,
        "headless": False,
        "no_open": False,
        "soak": False,
        "soak_headless_after_first": True,
        "interval": 15,
        "max_cycles": 0,
        "seed": 20260101,
        "devices": [],
        "routes": "",
        "skip_narrative": False,
        "publish_latest": True,
    }
    for a in argv:
        if a == "--quick":
            opts["quick"] = True
        elif a == "--headless":
            opts["headless"] = True
        elif a == "--no-open":
            opts["no_open"] = True
        elif a == "--skip-narrative":
            opts["skip_narrative"] = True
        elif a == "--no-latest":
            opts["publish_latest"] = False
        elif a in ("--soak", "--continuous"):
            opts["soak"] = True
        elif a == "--soak-render-all":
            opts["soak_headless_after_first"] = False
        elif a.startswith("--config="):
            opts["config"] = a[9:].strip()
        elif a.startswith("--interval="):
            opts["interval"] = max(0, int(a[11:]))
        elif a.startswith("--max-cycles="):
            opts["max_cycles"] = max(0, int(a[13:]))
        elif a.startswith("--seed="):
            opts["seed"] = int(a.split("=", 1)[1])
        elif a.startswith("--devices="):
            opts["devices"] = [x.strip() for x in a[10:].split(",") if x.strip()]
        elif a.startswith("--routes="):
            opts["routes"] = a[9:].strip()
    return opts


def load_config(path_str: str) -> dict:
    p = Path(path_str).expanduser().resolve()
    if not p.exists():
        raise FileNotFoundError(f"Config not found: {p}. Copy qa_config.example.json to qa_config.json first.")
    cfg = json.loads(p.read_text(encoding="utf-8"))
    if os.environ.get("GODOT"):
        cfg["godot_bin"] = os.environ["GODOT"]
    return cfg


def load_devices(opts: dict) -> list[dict]:
    all_devs = json.loads(DEVICES_JSON.read_text(encoding="utf-8"))["devices"]
    if opts["devices"]:
        wanted = set(opts["devices"])
        return [d for d in all_devs if d["id"] in wanted]
    if opts["quick"]:
        return [d for d in all_devs if d.get("quick", False)]
    return all_devs


def extract_runtime_errors(output: str, device_id: str) -> list[dict]:
    found: list[dict] = []
    seen: set[str] = set()
    for line in output.splitlines():
        s = line.strip()
        if not s or any(b in s for b in BENIGN_ERROR_PATTERNS):
            continue
        if s.startswith("SCRIPT ERROR:") or s.startswith("ERROR:") or "Parse Error:" in s:
            key = re.sub(r"\d+", "#", s)[:90]
            if key in seen:
                continue
            seen.add(key)
            found.append(
                {
                    "device": device_id,
                    "severity": "CRITICAL",
                    "category": "RUNTIME",
                    "code": "GODOT_RUNTIME_ERROR",
                    "screen": "runtime",
                    "route": "Godot Runtime Log",
                    "message": s[:240],
                    "node_path": "",
                    "rect": [0, 0, 0, 0],
                    "screenshot": "",
                }
            )
    return found


def run_device(cfg: dict, dev: dict, out_dir: Path, opts: dict, run_seed: int, force_headless: bool) -> dict:
    did = dev["id"]
    w, h = int(dev["width"]), int(dev["height"])
    portrait = bool(dev.get("portrait", False))
    mobile = bool(dev.get("mobile", portrait))
    safe_top = float(dev.get("safe_top", 0))
    safe_bot = float(dev.get("safe_bottom", 0))
    safe_left = float(dev.get("safe_left", 0))
    safe_right = float(dev.get("safe_right", 0))
    use_headless = opts["headless"] or force_headless
    routes = opts["routes"] or cfg.get("default_routes", "ui,gameplay,softlock,fuzz")

    cmd = [cfg["godot_bin"]]
    if use_headless:
        cmd.append("--headless")
    else:
        cmd.extend(["--resolution", f"{w}x{h}"])
    cmd.extend(["--path", str(Path(cfg["project_root"]).expanduser().resolve()), cfg["runner_scene"], "--"])
    cmd.extend(cfg.get("extra_godot_args", []))
    cmd.extend(
        [
            "--qa-bot",
            f"--qa-device={did}",
            f"--win={w}x{h}",
            f"--portrait={'1' if portrait else '0'}",
            f"--mobile={'1' if mobile else '0'}",
            f"--qa-safe-top={safe_top:.1f}",
            f"--qa-safe-bottom={safe_bot:.1f}",
            f"--qa-safe-left={safe_left:.1f}",
            f"--qa-safe-right={safe_right:.1f}",
            f"--paper-bg={cfg.get('paper_bg_hex', '#F6EEDC')}",
            f"--out={out_dir}",
            f"--routes={routes}",
            f"--seed={run_seed}",
            f"--capture={'0' if use_headless else '1'}",
        ]
    )

    res_file = out_dir / f"result_{did}.json"
    res_file.unlink(missing_ok=True)
    timeout = int(cfg.get("runner_timeout_seconds", 120))
    print(f"▶ [{did}] {dev['name']} ({w}x{h}, seed={run_seed}, {'headless' if use_headless else 'rendered'}) ...")
    t0 = time.time()
    try:
        with tempfile.TemporaryDirectory(prefix="godot-qa-") as run_home:
            proc = subprocess.run(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8",
                errors="replace", timeout=timeout, env={**os.environ, "HOME": run_home, "XDG_DATA_HOME": run_home},
            )
        stdout_txt, rc = proc.stdout, proc.returncode
    except subprocess.TimeoutExpired as exc:
        partial = exc.stdout or ""
        stdout_txt = partial.decode("utf-8", errors="replace") if isinstance(partial, bytes) else partial
        stdout_txt += f"\n[QABot] timed out after {timeout}s"
        rc = 124
    elapsed = time.time() - t0
    log_path = out_dir / "logs" / f"{did}_s{run_seed}.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(stdout_txt, encoding="utf-8")

    try:
        data = json.loads(res_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = None
    missing_result = not isinstance(data, dict) or data.get("device_id") != did
    if missing_result:
        data = {
            "device_id": did,
            "window_size": [w, h],
            "viewport_size": [w, h],
            "portrait": portrait,
            "mobile": mobile,
            "safe_top": safe_top,
            "safe_bottom": safe_bot,
            "safe_left": safe_left,
            "safe_right": safe_right,
            "checks_passed": 0,
            "checks_failed": 0,
            "screens_audited": [],
            "route_log": [],
            "issues": [],
        }

    data["device_name"] = dev["name"]
    data["device_category"] = dev.get("category", "")
    data["elapsed_sec"] = round(elapsed, 1)
    data["exit_code"] = rc
    data["seed"] = run_seed

    rt_errs = extract_runtime_errors(stdout_txt, did)
    if rc != 0 or missing_result:
        code = "PROCESS_TIMEOUT" if rc == 124 else "PROCESS_CRASH" if rc else "RESULT_MISSING"
        reason = (f"Godot timed out after {timeout}s" if rc == 124 else
                  f"Godot exited with code {rc}" if rc else "Godot did not return a valid result")
        rt_errs.append(
            {
                "device": did,
                "severity": "CRITICAL",
                "category": "RUNTIME",
                "code": code,
                "screen": "runtime",
                "route": f"Godot Process (seed={run_seed})",
                "message": f"{reason} (see logs/{did}_s{run_seed}.log)",
                "node_path": "",
                "rect": [0, 0, 0, 0],
                "screenshot": "",
            }
        )
    data["issues"].extend(rt_errs)
    data["checks_failed"] = int(data.get("checks_failed", 0)) + len(rt_errs)
    print(f"  ✓ [{did}] {elapsed:.1f}s | passed {data['checks_passed']} | issues {len(data['issues'])}")
    return data


def recent_playthroughs(results: list[dict]) -> list[tuple[str, dict]]:
    return [(device["device_name"], run) for device in results for run in device.get("playthroughs", [])]


def annotate_screenshots(results: list[dict], out_dir: Path) -> None:
    if Image is None:
        return
    ann_dir = out_dir / "screenshots_annotated"
    ann_dir.mkdir(parents=True, exist_ok=True)
    for res in results:
        vp = res.get("viewport_size", [540, 960])
        vp_w, vp_h = max(1.0, float(vp[0])), max(1.0, float(vp[1]))
        safe_top = float(res.get("safe_top", 0))
        safe_bot = float(res.get("safe_bottom", 0))
        safe_left = float(res.get("safe_left", 0))
        safe_right = float(res.get("safe_right", 0))
        portrait = bool(res.get("portrait", False))
        mobile = bool(res.get("mobile", portrait))

        by_shot: dict[str, list[dict]] = {}
        for iss in res.get("issues", []):
            if iss.get("screenshot"):
                by_shot.setdefault(iss["screenshot"], []).append(iss)

        for scr in res.get("screens_audited", []):
            sp = scr.get("screenshot", "")
            if not sp or not (out_dir / sp).exists():
                continue
            try:
                img = Image.open(out_dir / sp).convert("RGBA")
                overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
                draw = ImageDraw.Draw(overlay)
                sx, sy = img.width / vp_w, img.height / vp_h

                if portrait and safe_top > 0:
                    st_y = min(img.height - 1, max(1, int(round(safe_top * sy))))
                    draw.rectangle([0, 0, img.width, st_y], fill=(0, 180, 255, 55))
                    draw.line([0, st_y, img.width, st_y], fill=(0, 210, 255, 220), width=2)
                    pw, ph = int(img.width * 0.30), max(14, int(st_y * 0.44))
                    px0, py0 = (img.width - pw) // 2, max(4, int(st_y * 0.16))
                    draw.rounded_rectangle([px0, py0, px0 + pw, py0 + ph], radius=ph // 2, fill=(10, 10, 14, 185))
                if portrait and safe_bot > 0:
                    sb_y = max(0, img.height - int(round(safe_bot * sy)))
                    draw.rectangle([0, sb_y, img.width, img.height], fill=(0, 180, 255, 45))
                    draw.line([0, sb_y, img.width, sb_y], fill=(0, 210, 255, 200), width=2)
                if (not portrait) and mobile and safe_left > 0:
                    sl_x = min(img.width - 1, max(1, int(round(safe_left * sx))))
                    draw.rectangle([0, 0, sl_x, img.height], fill=(0, 180, 255, 55))
                    draw.line([sl_x, 0, sl_x, img.height], fill=(0, 210, 255, 220), width=2)
                    ph, pw = int(img.height * 0.30), max(14, int(sl_x * 0.44))
                    px0, py0 = max(4, int(sl_x * 0.16)), (img.height - ph) // 2
                    draw.rounded_rectangle([px0, py0, px0 + pw, py0 + ph], radius=pw // 2, fill=(10, 10, 14, 185))
                if (not portrait) and mobile and safe_right > 0:
                    sr_x = max(0, img.width - int(round(safe_right * sx)))
                    draw.rectangle([sr_x, 0, img.width, img.height], fill=(0, 180, 255, 45))
                    draw.line([sr_x, 0, sr_x, img.height], fill=(0, 210, 255, 200), width=2)

                shot_issues = by_shot.get(sp, [])
                for idx, iss in enumerate(shot_issues, start=1):
                    r = iss.get("rect", [0, 0, 0, 0])
                    if len(r) == 4 and r[2] > 0 and r[3] > 0:
                        rx0 = max(0, min(img.width - 2, int(round(r[0] * sx))))
                        ry0 = max(0, min(img.height - 2, int(round(r[1] * sy))))
                        rx1 = max(rx0 + 2, min(img.width - 1, int(round((r[0] + r[2]) * sx))))
                        ry1 = max(ry0 + 2, min(img.height - 1, int(round((r[1] + r[3]) * sy))))
                        draw.rectangle([rx0, ry0, rx1, ry1], fill=(235, 45, 45, 48), outline=(240, 35, 35, 245), width=3)
                        bx1, by0 = min(img.width - 1, rx0 + 28), max(0, ry0 - 18)
                        draw.rectangle([rx0, by0, bx1, max(by0 + 18, ry0)], fill=(220, 30, 30, 235))
                        draw.text((rx0 + 5, by0 + 2), f"#{idx}", fill=(255, 255, 255, 255))

                merged = Image.alpha_composite(img, overlay).convert("RGB")
                ann_rel = f"screenshots_annotated/{Path(sp).name}"
                merged.save(out_dir / ann_rel, format="PNG")
                scr["annotated_screenshot"] = ann_rel
                for iss in shot_issues:
                    iss["annotated_screenshot"] = ann_rel
            except Exception as e:
                print(f"  [warn] annotation failed for {sp}: {e}")


def write_ai_handoff_md(cfg: dict, results: list[dict], unique_issues: list[dict], out_dir: Path, run_label: str) -> None:
    sev_order = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}
    sev_counts = {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0}
    for i in unique_issues:
        sev_counts[i["severity"]] = sev_counts.get(i["severity"], 0) + 1

    grouped: dict[str, dict] = {}
    for iss in sorted(unique_issues, key=lambda x: (sev_order.get(x["severity"], 9), x["code"], x["screen"])):
        msg_norm = re.sub(r"\d+", "#", iss["message"])[:55]
        gkey = f"{iss['severity']}|{iss['code']}|{iss['screen']}|{msg_norm}"
        if gkey not in grouped:
            grouped[gkey] = {
                "severity": iss["severity"],
                "category": iss["category"],
                "code": iss["code"],
                "screen": iss["screen"],
                "route": iss["route"],
                "sample_message": iss["message"],
                "node_path": iss.get("node_path", ""),
                "devices": [],
                "screenshots": [],
            }
        if iss["device"] not in grouped[gkey]["devices"]:
            grouped[gkey]["devices"].append(iss["device"])
        shot = iss.get("annotated_screenshot") or iss.get("screenshot") or ""
        if shot and shot not in grouped[gkey]["screenshots"]:
            grouped[gkey]["screenshots"].append(shot)

    hints = cfg.get("screen_file_hints", {})
    lines = [
        f"# Cross-AI Fix Handoff — {cfg.get('project_name', 'Godot Game')} (Run: {run_label})",
        "",
        "> **For ANY AI Coding Assistant (Claude Code / Codex / Cursor / Gemini CLI / Antigravity)**:",
        "> Read the project rules below first, resolve the deduplicated issues in priority order, and run the verification commands at the bottom.",
        "",
        "## 1. Project & Run Overview",
        f"- **Project Root**: `{cfg.get('project_root', '.')}`",
        f"- **Godot Binary**: `{cfg.get('godot_bin', 'godot')}`",
        f"- **Devices Tested**: {len(results)} | **Checks Passed**: {sum(int(r.get('checks_passed', 0)) for r in results)} | **Unique Issues**: {len(unique_issues)} (**{len(grouped)} root-cause groups**; CRITICAL: {sev_counts['CRITICAL']} / HIGH: {sev_counts['HIGH']} / MEDIUM: {sev_counts['MEDIUM']} / LOW: {sev_counts['LOW']})",
        "",
        "## 2. Mandatory Project Engineering Rules",
    ]
    for idx, rule in enumerate(cfg.get("project_rules", []), start=1):
        lines.append(f"{idx}. {rule}")

    lines.extend(["", "## 3. Deduplicated Bug Queue", ""])
    if not grouped:
        lines.append("🎉 **0 automated issues found!**")
    else:
        for idx, g in enumerate(grouped.values(), start=1):
            lines.append(f"### Issue #{idx}: [{g['severity']} / {g['category']}] `{g['code']}` @ `{g['screen']}`")
            lines.append(f"- **Devices ({len(g['devices'])})**: `{', '.join(g['devices'])}`")
            lines.append(f"- **Route**: {g['route']}")
            lines.append(f"- **Detail**: {g['sample_message']}")
            if hints.get(g["screen"]):
                lines.append(f"- **Likely Files**: {hints[g['screen']]}")
            if g["node_path"]:
                lines.append(f"- **Node Path**: `{g['node_path']}`")
            if g["screenshots"]:
                lines.append(f"- **Annotated Screenshot**: `{out_dir / g['screenshots'][0]}`")
            lines.append(f"- **Single-Device Repro**: `python3 run_qa_bot.py --devices={g['devices'][0]} --no-open`")
            lines.append("")

    lines.extend(["## 4. Mandatory Verification Commands (Run Sequentially)", "```bash"])
    for vc in cfg.get("verify_commands", []):
        lines.append(vc)
    lines.extend(["```", ""])
    (out_dir / "AI_FIX_HANDOFF.md").write_text("\n".join(lines), encoding="utf-8")


def write_summary_md(cfg: dict, results: list[dict], all_issues: list[dict], out_dir: Path, run_id: str) -> None:
    lines = [
        f"# {cfg.get('project_name', 'Godot Game')} QA Report ({run_id})",
        "",
        f"- Devices: **{len(results)}** | Checks Passed: **{sum(int(r.get('checks_passed', 0)) for r in results)}** | Unique Issues: **{len(all_issues)}**",
        "- Visual Triage Dashboard: open **`index.html`**",
        "- Cross-AI Fix Spec: open **`AI_FIX_HANDOFF.md`**",
        "",
        "| Device | Category | Window | Viewport | Safe (T/B/L/R) | Passed | Issues | Time |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        ws, vs = r.get("window_size", [0, 0]), r.get("viewport_size", [0, 0])
        lines.append(
            f"| {r['device_name']} | {r['device_category']} | {ws[0]}×{ws[1]} | {vs[0]}×{vs[1]} | {int(r.get('safe_top',0))}/{int(r.get('safe_bottom',0))}/{int(r.get('safe_left',0))}/{int(r.get('safe_right',0))} | {r['checks_passed']} | {len(r['issues'])} | {r['elapsed_sec']}s |"
        )
    runs = recent_playthroughs(results)
    if runs:
        lines.extend(["", "## Playthroughs", "", "| Device | Route | Seed | Outcome | NPC events | Last checkpoint |",
                      "|---|---|---|---|---|---|"])
        for device_name, run in runs:
            last = next(reversed(run.get("checkpoints", [])), "")
            cells = (device_name, run["route"], run["seed"], run["status"], len(run.get("npc_events", [])), last)
            lines.append("| " + " | ".join(str(cell).replace("|", "\\|").replace("\n", " ") for cell in cells) + " |")
    (out_dir / "SUMMARY.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_html_dashboard(cfg: dict, results: list[dict], all_issues: list[dict], out_dir: Path, run_id: str) -> None:
    sev_counts = {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0}
    for i in all_issues:
        sev_counts[i["severity"]] = sev_counts.get(i["severity"], 0) + 1
    total_passed = sum(int(r.get("checks_passed", 0)) for r in results)
    total_screens = sum(len(r.get("screens_audited", [])) for r in results)
    data_blob = json.dumps({"run_id": run_id, "devices": results, "issues": all_issues}, ensure_ascii=False)
    data_blob = data_blob.replace("<", "\\u003c")
    pname = html.escape(cfg.get("project_name", "Godot 4 Game"))
    playthrough_rows = []
    for device_name, run in recent_playthroughs(results):
        title = html.escape(f"{device_name} · {run['route']} · {run['seed']} · {run['status']}")
        detail = html.escape(str(run.get("detail", "")))
        checkpoints = "".join(f"<li>{html.escape(str(step))}</li>" for step in run.get("checkpoints", []))
        event_count = len(run.get("npc_events", []))
        playthrough_rows.append(f"<details><summary>{title} · {event_count} NPC events</summary><p>{detail}</p><ol>{checkpoints}</ol></details>")
    playthrough_section = "<section><h2>Playthroughs</h2>" + "".join(playthrough_rows) + "</section>" if playthrough_rows else ""
    page = f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0">
<title>{pname} QA Dashboard — {html.escape(run_id)}</title>
<style>
  :root {{ --bg:#141210; --card:#1f1b17; --border:#3a3128; --text:#f3eadb; --muted:#b0a390; --crit:#ef4444; --high:#f97316; --med:#eab308; --low:#38bdf8; --ok:#22c55e; --accent:#d4a359; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; font-family:-apple-system,"PingFang TC",sans-serif; background:var(--bg); color:var(--text); }}
  header {{ padding:18px 24px; border-bottom:1px solid var(--border); display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:10px; background:#1a1612; position:sticky; top:0; z-index:20; }}
  h1 {{ margin:0; font-size:19px; color:var(--accent); }}
  .sub {{ font-size:12px; color:var(--muted); }}
  .wrap {{ max-width:1360px; margin:0 auto; padding:18px 22px 60px; }}
  .stats {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(140px,1fr)); gap:10px; margin-bottom:18px; }}
  .stat {{ background:var(--card); border:1px solid var(--border); border-radius:10px; padding:12px; }}
  .stat .v {{ font-size:24px; font-weight:700; margin-top:4px; }}
  .tabs {{ display:flex; gap:8px; margin-bottom:14px; border-bottom:1px solid var(--border); padding-bottom:10px; }}
  .tab {{ background:var(--card); color:var(--muted); border:1px solid var(--border); padding:7px 14px; border-radius:8px; cursor:pointer; font-size:13px; }}
  .tab.active {{ background:var(--accent); color:#1a140d; font-weight:700; border-color:var(--accent); }}
  .filters {{ display:flex; flex-wrap:wrap; gap:8px; margin-bottom:14px; align-items:center; }}
  select,input[type=text],button {{ background:var(--card); color:var(--text); border:1px solid var(--border); border-radius:7px; padding:7px 10px; font-size:13px; }}
  button {{ cursor:pointer; }}
  button.primary {{ background:var(--accent); color:#1b140b; font-weight:700; border-color:var(--accent); }}
  .issue-list {{ display:grid; gap:10px; }}
  .issue {{ background:var(--card); border:1px solid var(--border); border-left:5px solid var(--high); border-radius:10px; padding:12px; display:grid; grid-template-columns:1fr 220px; gap:12px; }}
  .issue.CRITICAL {{ border-left-color:var(--crit); }} .issue.HIGH {{ border-left-color:var(--high); }} .issue.MEDIUM {{ border-left-color:var(--med); }} .issue.LOW {{ border-left-color:var(--low); }}
  .issue.triaged-fix {{ box-shadow:0 0 0 1px var(--ok) inset; }} .issue.triaged-skip {{ opacity:.45; }}
  .badge {{ display:inline-block; padding:2px 8px; border-radius:999px; font-size:11px; font-weight:700; margin-right:6px; }}
  .b-CRITICAL {{ background:rgba(239,68,68,.2); color:#fca5a5; }} .b-HIGH {{ background:rgba(249,115,22,.2); color:#fdba74; }}
  .b-MEDIUM {{ background:rgba(234,179,8,.2); color:#fde047; }} .b-LOW {{ background:rgba(56,189,248,.2); color:#7dd3fc; }}
  .b-dev {{ background:rgba(212,163,89,.18); color:#f3d59b; }}
  .msg {{ font-size:14px; margin:8px 0 6px; line-height:1.5; }} .meta {{ font-size:12px; color:var(--muted); word-break:break-all; }}
  .triage-row {{ margin-top:8px; display:flex; gap:8px; }}
  .triage-row button.on-fix {{ background:#14532d; border-color:var(--ok); color:#bbf7d0; }} .triage-row button.on-skip {{ background:#3f3f46; }}
  .thumb {{ width:100%; max-height:240px; object-fit:contain; border-radius:8px; border:1px solid var(--border); cursor:zoom-in; background:#0c0b0a; }}
  .gallery {{ display:grid; grid-template-columns:repeat(auto-fill,minmax(230px,1fr)); gap:12px; }}
  .gcard {{ background:var(--card); border:1px solid var(--border); border-radius:10px; padding:10px; }}
  .gcard img {{ width:100%; height:240px; object-fit:contain; border-radius:6px; cursor:zoom-in; background:#0c0b0a; }}
  .lightbox {{ position:fixed; inset:0; background:rgba(0,0,0,.88); display:none; justify-content:center; align-items:center; z-index:99; padding:24px; cursor:zoom-out; }}
  .lightbox img {{ max-width:95vw; max-height:92vh; border-radius:10px; border:2px solid var(--accent); }}
  .empty {{ padding:36px; text-align:center; background:var(--card); border-radius:12px; border:1px solid var(--border); color:var(--ok); }}
</style></head>
<body>
<header>
  <div><h1>{pname} — Cross-Device QA Dashboard</h1><div class="sub">Run: {html.escape(run_id)} | Cyan = Safe Area / Dynamic Island | Red = Flagged Control</div></div>
  <div style="display:flex;gap:8px;flex-wrap:wrap;">
    <a href="AI_FIX_HANDOFF.md" target="_blank" style="text-decoration:none;"><button>🤖 Open AI_FIX_HANDOFF.md</button></a>
    <button class="primary" onclick="copyFixList()">📋 Copy Selected Fix List</button>
  </div>
</header>
<div class="wrap">
  {playthrough_section}
  <div class="stats">
    <div class="stat"><div class="sub">Devices</div><div class="v">{len(results)}</div></div>
    <div class="stat"><div class="sub">Screens</div><div class="v">{total_screens}</div></div>
    <div class="stat"><div class="sub">Checks Passed</div><div class="v" style="color:var(--ok)">{total_passed}</div></div>
    <div class="stat"><div class="sub">CRITICAL / HIGH</div><div class="v" style="color:var(--crit)">{sev_counts['CRITICAL']} / {sev_counts['HIGH']}</div></div>
    <div class="stat"><div class="sub">MEDIUM / LOW</div><div class="v" style="color:var(--med)">{sev_counts['MEDIUM']} / {sev_counts['LOW']}</div></div>
  </div>
  <div class="tabs">
    <button class="tab active" onclick="switchTab('issues',this)">🐞 Issues ({len(all_issues)})</button>
    <button class="tab" onclick="switchTab('gallery',this)">🖼️ Screenshots ({total_screens})</button>
  </div>
  <div id="tab-issues">
    <div class="filters">
      <select id="f-dev" onchange="renderIssues()"><option value="">All Devices</option></select>
      <select id="f-sev" onchange="renderIssues()"><option value="">All Severities</option><option>CRITICAL</option><option>HIGH</option><option>MEDIUM</option><option>LOW</option></select>
      <input type="text" id="f-q" placeholder="Filter..." oninput="renderIssues()">
    </div>
    <div id="issue-list" class="issue-list"></div>
  </div>
  <div id="tab-gallery" style="display:none;"><div id="gallery-grid" class="gallery"></div></div>
</div>
<div class="lightbox" id="lb" onclick="this.style.display='none'"><img id="lb-img" src=""></div>
<script>
const DATA={data_blob}; const LS="qa_triage_"+DATA.run_id; let tr=JSON.parse(localStorage.getItem(LS)||"{{}}");
DATA.devices.forEach(d=>document.getElementById("f-dev").add(new Option(d.device_name,d.device_id)));
function switchTab(t,b){{ ["issues","gallery"].forEach(x=>document.getElementById("tab-"+x).style.display=x===t?"block":"none"); document.querySelectorAll(".tab").forEach(x=>x.classList.remove("active")); b.classList.add("active"); }}
function zoom(s){{ document.getElementById("lb-img").src=s; document.getElementById("lb").style.display="flex"; }}
function setT(i,s){{ if(tr[i]===s) delete tr[i]; else tr[i]=s; localStorage.setItem(LS,JSON.stringify(tr)); renderIssues(); }}
function renderIssues(){{
  const dv=document.getElementById("f-dev").value, sv=document.getElementById("f-sev").value, q=document.getElementById("f-q").value.trim().toLowerCase();
  const list=DATA.issues.map((it,idx)=>({{...it,_i:idx}})).filter(it=>(!dv||it.device===dv)&&(!sv||it.severity===sv)&&(!q||(it.message+it.code+it.screen).toLowerCase().includes(q)));
  document.getElementById("issue-list").innerHTML=list.length?list.map(it=>{{
    const st=tr[it._i]||"", shot=it.annotated_screenshot||it.screenshot||"";
    return `<div class="issue ${{it.severity}} ${{st?'triaged-'+st:''}}"><div>
      <div><span class="badge b-${{it.severity}}">${{it.severity}}</span><span class="badge b-dev">${{it.device}}</span><span class="badge">${{it.category}}/${{it.code}}</span><span class="meta">${{it.screen}}</span></div>
      <div class="msg">${{it.message}}</div><div class="meta">${{it.route}} ${{it.node_path}}</div>
      <div class="triage-row"><button class="${{st==='fix'?'on-fix':''}}" onclick="setT(${{it._i}},'fix')">✅ Fix</button><button class="${{st==='skip'?'on-skip':''}}" onclick="setT(${{it._i}},'skip')">⏭ Skip</button></div>
    </div><div>${{shot?`<img class="thumb" src="${{shot}}" onclick="zoom('${{shot}}')">`:''}}</div></div>`;
  }}).join(""):`<div class="empty">🎉 No issues match the current filter!</div>`;
}}
function renderGallery(){{
  const cards=[];
  DATA.devices.forEach(d=>(d.screens_audited||[]).forEach(s=>{{ const src=s.annotated_screenshot||s.screenshot; if(src) cards.push(`<div class="gcard"><img src="${{src}}" onclick="zoom('${{src}}')"><div class="meta"><b>${{d.device_name}}</b><br>${{s.screen}} (issues: ${{s.issues_found}})</div></div>`); }}));
  document.getElementById("gallery-grid").innerHTML=cards.join("")||`<div class="empty">No screenshots (headless mode).</div>`;
}}
function copyFixList(){{
  const p=DATA.issues.map((it,idx)=>({{...it,_i:idx}})).filter(it=>tr[it._i]==='fix'); const t=p.length?p:DATA.issues;
  navigator.clipboard.writeText("Please fix these QA Bot issues:\\n"+t.map((it,i)=>`${{i+1}}. [${{it.severity}}/${{it.code}} @${{it.device}}:${{it.screen}}] ${{it.message}}`).join("\\n")).then(()=>alert(`Copied ${{t.length}} issues!`));
}}
renderIssues(); renderGallery();
</script></body></html>"""
    (out_dir / "index.html").write_text(page, encoding="utf-8")


def _issue_dedup_key(iss: dict) -> str:
    msg_norm = re.sub(r"\d+", "#", str(iss.get("message", "")))[:60]
    node_norm = re.sub(r"@\w+@\d+|\d+", "#", str(iss.get("node_path", "")))
    return f"{iss.get('device')}|{iss.get('screen')}|{iss.get('code')}|{node_norm}|{msg_norm}"


def _update_latest_symlink(out_dir: Path) -> None:
    latest = REPORTS_ROOT / "latest"
    if latest.is_symlink() or latest.exists():
        if latest.is_symlink():
            latest.unlink()
        else:
            shutil.rmtree(latest)
    latest.symlink_to(out_dir.name)


def _flush(cfg: dict, results_map: dict[str, dict], unique_issues: list[dict], out_dir: Path, label: str, publish_latest: bool) -> None:
    results = list(results_map.values())
    annotate_screenshots(results, out_dir)
    (out_dir / "issues.json").write_text(
        json.dumps({"run_id": label, "devices": results, "issues": unique_issues}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    write_summary_md(cfg, results, unique_issues, out_dir, label)
    write_ai_handoff_md(cfg, results, unique_issues, out_dir, label)
    write_html_dashboard(cfg, results, unique_issues, out_dir, label)
    if publish_latest:
        _update_latest_symlink(out_dir)


def main() -> int:
    opts = parse_args(sys.argv[1:])
    cfg = load_config(opts["config"])
    devices = load_devices(opts)
    if not devices:
        print("No matching device profiles.", file=sys.stderr)
        return 2
    run_id = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    REPORTS_ROOT.mkdir(parents=True, exist_ok=True)
    prefix = f"soak_{run_id}_" if opts["soak"] else f"{run_id}_"
    out_dir = Path(tempfile.mkdtemp(prefix=prefix, dir=REPORTS_ROOT))
    run_id = out_dir.name
    if opts["soak"]:
        scope = f"up to {opts['max_cycles']} cycles" if opts["max_cycles"] else "no time or cycle limit"
        print(f"Continuous QA ({scope}). Press Ctrl+C to stop.")

    results_map: dict[str, dict] = {}
    unique_issues: list[dict] = []
    seen_keys: set[str] = set()
    cycle = 0
    opened = False

    try:
        while True:
            cycle += 1
            force_headless = opts["soak"] and opts["soak_headless_after_first"] and cycle > 1
            if cycle == 1 and not opts["skip_narrative"] and run_narrative_audit is not None:
                proj_path = Path(cfg.get("project_root") or cfg.get("godot_project_path") or ".").resolve()
                rules_file = BOT_ROOT / "narrative_rules.json"
                nres = run_narrative_audit(proj_path, out_dir, rules_file if rules_file.exists() else None)
                results_map["static_narrative"] = nres
                for iss in nres.get("issues", []):
                    k = _issue_dedup_key(iss)
                    if k not in seen_keys:
                        seen_keys.add(k)
                        iss["first_seen_cycle"] = cycle
                        unique_issues.append(iss)
                print(
                    f"[Cycle 1 Narrative/Naming Audit] passed={nres['checks_passed']} "
                    f"issues={len(nres['issues'])} hash={nres.get('narrative_hash', '')}"
                )
            for idx, dev in enumerate(devices):
                seed = opts["seed"] + (cycle - 1) * 997 + idx * 31
                res = run_device(cfg, dev, out_dir, opts, seed, force_headless)
                did = dev["id"]
                if did in results_map:
                    prev = results_map[did]
                    prev["checks_passed"] = int(prev.get("checks_passed", 0)) + int(res.get("checks_passed", 0))
                    prev["checks_failed"] = int(prev.get("checks_failed", 0)) + int(res.get("checks_failed", 0))
                    prev["elapsed_sec"] = round(float(prev.get("elapsed_sec", 0)) + float(res.get("elapsed_sec", 0)), 1)
                    prev["playthroughs"] = (prev.get("playthroughs", []) + res.get("playthroughs", []))[-20:]
                else:
                    results_map[did] = res
                for iss in res.get("issues", []):
                    k = _issue_dedup_key(iss)
                    if k not in seen_keys:
                        seen_keys.add(k)
                        iss["first_seen_cycle"] = cycle
                        unique_issues.append(iss)
                        if iss not in results_map[did]["issues"]:
                            results_map[did]["issues"].append(iss)
                label = f"{run_id} (cycle {cycle})" if opts["soak"] else run_id
                _flush(cfg, results_map, unique_issues, out_dir, label, opts["publish_latest"])
            if not opened and not opts["no_open"] and sys.platform == "darwin":
                opened = True
                subprocess.run(["open", str(out_dir / "index.html")], check=False)
            if not opts["soak"] or (opts["max_cycles"] > 0 and cycle >= opts["max_cycles"]):
                break
            print(f"⏳ Cycle {cycle} done ({len(unique_issues)} unique issues). Sleeping {opts['interval']}s...")
            time.sleep(opts["interval"])
    except KeyboardInterrupt:
        print("\n[QABot] Stopped cleanly; cumulative reports saved.")

    print(f"\nDone! Dashboard: {out_dir / 'index.html'} | AI Handoff: {out_dir / 'AI_FIX_HANDOFF.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
