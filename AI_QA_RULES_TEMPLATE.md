# Cross-AI Game QA & Mobile/PC Engineering Ruleset Template

> **Drop this file into any Godot 4 game repo** (or let `run_qa_bot.py` embed it into `AI_FIX_HANDOFF.md`) so **Claude Code, Codex, Cursor, Gemini CLI, and Antigravity** share identical engineering guardrails and never re-introduce classic mobile/PC regressions.

## 1. Visual & Multi-Device Layout Guardrails
1. **Four-Edge Dynamic Safe Area (`safe_top / safe_bottom / safe_left / safe_right`)**:
   - Never hardcode `44px` or `48px` for notches! iPhone 15/16 Pro Dynamic Island reaches `~81px` in `540px` portrait logical space and `~88px` on the left/right edge in mobile landscape.
   - Always read `DisplayServer.get_display_safe_area()` scaled by `visible_rect / window_size` (with QA CLI override flags `--qa-safe-top/bottom/left/right` so macOS bots can test real Dynamic Island geometry without a phone).
2. **Portrait ↔ Mobile Landscape Auto-Rotation**:
   - On iOS/Android/Mobile Web, watch `get_window().size_changed`: `size.y >= size.x` → portrait (`540×960` base), `size.x > size.y` → mobile landscape (`1280×720` base while keeping `is_mobile_ui() == true`).
   - Emit `layout_changed(is_portrait)` so active views rebuild cleanly on rotation without losing game state.
3. **PC Zero-Impact Isolation**:
   - Desktop PC (`is_mobile_ui() == false`) must always see `safe_top == safe_bottom == safe_left == safe_right == 0.0`.
   - Mobile asset compression and iOS/Web exports must run in an isolated staging directory without touching original PC art assets or `project.godot`.

## 2. Readability & Contrast Guardrails
4. **Light-Paper `CheckBox` / `Button` 5-State Contrast**:
   - Godot's default theme uses white text for `font_hover_pressed_color` and `font_focus_color`. On touch devices, tapping a CheckBox leaves it in `hover_pressed` or `focus` state, making text turn invisible white on light backgrounds!
   - Always override all 5 font colors (`font_color`, `font_pressed_color`, `font_hover_color`, `font_hover_pressed_color`, `font_focus_color`), set `focus_mode = Control.FOCUS_NONE`, and assign `StyleBoxEmpty` to prevent focus flash.
5. **No Silent Text Cutoff (`...`)**:
   - Never cap descriptive cards to 2–3 lines with `OVERRUN_TRIM_ELLIPSIS` on mobile when a single-column scrollable card can show full readable text (`>= 13px`).
6. **Smart Tooltip Clamping**:
   - Tooltips/popovers triggered near top HUD bars must automatically flip **below** the anchor if `anchor.top - tip.height < safe_top`, and clamp horizontally inside `[safe_left + 6, vp.x - safe_right - 6]`.

## 3. Touch UX & Combat Clarity Guardrails
7. **Mobile `ScrollContainer` Touch Rule**:
   - Set `scroll_deadzone = 10`, set child cards/panels to `MOUSE_FILTER_PASS`, and trigger custom `gui_input` actions **only on release when pointer movement `<= 10px`**. Disable drag-and-drop inside mobile scroll lists.
8. **Auto-Fading Combat Banners**:
   - On portrait mobile screens, battle logs / dialogue banners placed above enemies must auto-fade (`~2.5s`) and stay compact (<= 2 lines) so they never permanently obstruct enemy intents or HP bars.

## 4. Softlock & State-Machine Invariant Guardrails
9. **Universal Progress Invariant + Stateful Softlock Fuzzing (`run_stateful_softlock_fuzzer`)**:
   - Don't only test known past softlocks — run a **30–50 step randomized state-machine fuzzer** every soak cycle (combining wins, deaths, retreats, penalties, bankruptcy, save/reload, town travel, and reincarnation in chaotic human order).
   - After EVERY single step, assert the **Universal Progress Invariant**: *the player MUST always have at least 1 valid progression action available* (e.g., `can_quest or can_dungeon or can_breakthrough or can_final_boss`), plus sanity invariants (`hp > 0`, `deck not empty`, `currency >= 0`, penalty/recoil states NEVER lock recovery quests).
   - When violated, automatically capture the exact `seed` + action trace into `AI_FIX_HANDOFF.md` for 100% deterministic reproduction.
   - Every save loader (`apply_dict`) must auto-heal corrupted or legacy softlocked states on load.
10. **Isolated Sequential Testing (`--test-saves`)**:
    - Never touch real player save slots during automated QA.
    - Always run Godot test suites sequentially to avoid isolated test-save collisions.

## 5. Cross-AI Handoff Protocol
- Every QA Bot run outputs `qa_bot_reports/latest/AI_FIX_HANDOFF.md` containing:
  1. Current environment & device test matrix results.
  2. Project-specific rules from `qa_config.json`.
  3. Deduplicated root-cause bug list (with severity, affected devices, script hints, node paths, annotated screenshot paths, and 1-line single-device repro commands).
  4. Mandatory post-fix verification commands.
- Any AI tool (Claude Code, Codex, Cursor, Gemini CLI, Antigravity) can read `AI_FIX_HANDOFF.md` directly and resolve issues with zero extra context.
