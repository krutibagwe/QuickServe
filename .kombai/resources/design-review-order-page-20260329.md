# Design Review Results: /order (Voice POS Order Page)

**Review Date**: 2026-03-29  
**Route**: `/order`  
**Focus Areas**: UX/Usability · Responsive/Mobile · Micro-interactions/Motion · Consistency

---

## Summary

The page has a strong conceptual foundation — a bold split-panel layout pairing an animated voice canvas with an order summary panel. However, the primary interaction model (voice wake word) is completely invisible to the user, the right-panel relies on raw HTML instead of the shadcn design system, and the hard-coded `w-[480px]` right panel makes the layout unusable on smaller screens. Addressing the three critical issues (missing wake word indicator, broken responsive layout, and missing `isStreaming` guard) would immediately unlock most of the UX value.

---

## Issues

| # | Issue | Criticality | Category | Location |
|---|-------|-------------|----------|----------|
| 1 | **Wake word listening state has no visible indicator** — `wakeWordListening` state is tracked but never rendered. Users who haven't read documentation have no idea they need to say "Hello" or that the system is actively listening for it. This is the core discovery mechanism of the whole product. | 🔴 Critical | UX/Usability | `page.tsx:98, 391` |
| 2 | **Right panel has a hardcoded `w-[480px]`** — no responsive breakpoints exist anywhere on the page. On viewports narrower than ~960px (tablets, smaller laptops), both panels squish horizontally and content overflows. | 🔴 Critical | Responsive | `page.tsx:709` |
| 3 | **Full-height split layout with no mobile fallback** — `flex h-screen` with no `flex-col` breakpoint means on mobile the layout stacks horizontally and collapses. A tablet user at a kiosk sees a broken UI. | 🔴 Critical | Responsive | `page.tsx:507` |
| 4 | **Transcript area has no overflow scroll container** — conversation messages accumulate below the mic button with no scrollable wrapper. On long sessions, messages push the voice level bar and error display off-screen. | 🟠 High | UX/Usability | `page.tsx:650-701` |
| 5 | **Left panel (~65% width) is mostly empty at idle state** — the animated background and large mic button leave a vast empty region. Prime real estate on a POS kiosk screen is wasted while ordering guidance and menu context are hidden on the right. | 🟠 High | UX/Usability | `page.tsx:511-703` |
| 6 | **Order items appear with no entry animation** — when the AI adds or modifies cart items, they pop in instantaneously. For a voice-driven interaction, the lack of an animated acknowledgement severs the cause-and-effect loop for the user. | 🟠 High | Micro-interactions | `page.tsx:743-779` |
| 7 | **Raw HTML `<button>` elements used throughout** instead of the shadcn `Button` component. This bypasses the design system's focus management, variant handling, and accessible attributes. | 🟠 High | Consistency | `page.tsx:583, 833, 869, 885` |
| 8 | **Raw `<select>` for language picker** instead of shadcn `Select` (or `NativeSelect`). The browser-native dropdown clashes visually and has no styling integration with the design system. | 🟠 High | Consistency | `page.tsx:717-730` |
| 9 | **VAD ring size delta is imperceptible** — `Math.min(vad.rms * 400, 80)px` means at low speech levels (rms ~0.01), the ring only grows by ~4px. Users get no visual feedback that the mic is picking up their voice until they are speaking loudly. | 🟡 Medium | Micro-interactions | `page.tsx:554-556` |
| 10 | **`WavyBackground` animation speed/intensity is constant** — the animated background doesn't react to the AI's current state (`idle`, `listening`, `speaking`, `processing`). Tying wave speed to state would create a cohesive ambient feedback system. | 🟡 Medium | Micro-interactions | `page.tsx:514-521` |
| 11 | **Hardcoded 🍔 emoji for all cart items** regardless of food category (pizza, drinks, desserts). This creates inaccurate visual context and looks unprofessional on a POS display. | 🟡 Medium | UX/Usability | `page.tsx:751` |
| 12 | **Order item quantity badge is below 44px touch target** — `px-3 py-1` on the quantity span renders at approximately 30px tall. POS kiosk interaction requires minimum 44×44px touch targets (WCAG 2.5.5). | 🟡 Medium | Responsive | `page.tsx:772` |
| 13 | **Language selector disabled while streaming but no tooltip explains why** — a user who tries to change language during a session gets a grayed-out control with no explanation. | 🟡 Medium | UX/Usability | `page.tsx:721` |
| 14 | **Order item cards and menu cards use custom `<div>` instead of shadcn `Card`** — duplicating border, shadow, and padding patterns instead of using the design system's `Card`, `CardHeader`, `CardContent` components. | 🟡 Medium | Consistency | `page.tsx:748, 932` |
| 15 | **`font-family` applied via inline `style` prop** (Georgia/Times New Roman for transcript lines) instead of a Tailwind design token or utility class, bypassing the established Geist font system. | ⚪ Low | Consistency | `page.tsx:659, 677, 693` |
| 16 | **No session inactivity timer or idle timeout** — on a public POS kiosk, an abandoned session should auto-reset. No countdown or visual timer exists. | ⚪ Low | UX/Usability | `page.tsx` (missing) |
| 17 | **No "Clear Order" action** — once items are in the cart, there is no way for the user to clear the cart via the UI (only via voice). Essential for a POS kiosk where a customer might want to start over. | ⚪ Low | UX/Usability | `page.tsx` (missing) |
| 18 | **Category filter tabs `flex-wrap` without horizontal scroll** — on a narrow right panel with many menu categories, tags wrap to multiple lines unpredictably, breaking the panel's fixed-height layout. | ⚪ Low | Responsive | `page.tsx:883` |

---

## Criticality Legend
- 🔴 **Critical**: Breaks functionality or violates core UX/accessibility standards
- 🟠 **High**: Significantly impacts user experience or design system integrity
- 🟡 **Medium**: Noticeable issue that should be addressed
- ⚪ **Low**: Nice-to-have improvement

---

## Next Steps (Prioritized)

```mermaid
graph TD
    A[🔴 Add Wake Word Indicator] --> D[Re-test onboarding UX]
    B[🔴 Fix Responsive Layout] --> D
    C[🔴 Add Transcript Scroll Container] --> D
    D --> E[🟠 Animate Cart Item Entry]
    E --> F[🟠 Replace raw buttons/select with shadcn]
    F --> G[🟡 Improve VAD ring sensitivity]
    G --> H[🟡 Remove hardcoded emoji]
    H --> I[⚪ Add inactivity timer + Clear Order]
```

### Recommended Fix Order

| Priority | Action | Files to Change |
|---|---|---|
| 1 | Show wake word listening badge (pulse dot + "Listening for Hello...") | `page.tsx:524-533` |
| 2 | Replace `w-[480px]` with `w-full md:w-[480px]` + add `flex-col md:flex-row` to split container | `page.tsx:507, 709` |
| 3 | Wrap transcript messages in a `max-h` scrollable container | `page.tsx:650` |
| 4 | Replace `<button>` with shadcn `Button` and `<select>` with shadcn `Select` | `page.tsx:583, 717, 833, 869, 885` |
| 5 | Wrap order items in `motion.div` with `initial/animate` for entry animation | `page.tsx:744` |
| 6 | Remove hardcoded 🍔 — map category to emoji/icon lookup | `page.tsx:751` |
| 7 | Add shadcn `Tooltip` to the disabled language selector | `page.tsx:721` |
| 8 | Add inactivity timeout + "Clear Order" button | `page.tsx` |
