# Water Billing System: Global Color Palette

Brand colors derived from the logo. Each color has a light mode and a dark mode value. In dark mode every color shifts lighter so it stays visible against dark backgrounds and keeps contrast between layers.

## Core colors

| Name | CSS token | Light mode | Dark mode | Used for |
|---|---|---|---|---|
| Ocean | `--wb-ocean` | `#1565C0` | `#2E7FE0` | Primary brand color, primary buttons, links, active states |
| Aqua | `--wb-aqua` | `#56D4EE` | `#8CE8F9` | Accents, highlights, focus rings, success-adjacent info |
| Teal | `--wb-teal` | `#1FA9C9` | `#35C2DE` | Secondary buttons, icons, secondary accents |
| Deep | `--wb-deep` | `#0B3D91` | `#1A5DB8` | Headers, sidebars, hover/pressed states on Ocean |
| Navy | `--wb-navy` | `#072A63` | `#0C2D66` | Darkest surfaces, text on light backgrounds, dial/gauge fills |

## Derived shades (wave gradient)

These are blends of the core colors, used for gradients and layered backgrounds. They are computed with `color-mix()`, so they follow light and dark mode automatically.

| Name | CSS token | Formula | Light mode | Dark mode |
|---|---|---|---|---|
| Wave 1 | `--wb-wave-1` | 40% Teal + 60% Aqua | `#3FC0DD` | `#6AD7EC` |
| Wave 2 | `--wb-wave-2` | 80% Teal + 20% Aqua | `#2AB0CF` | `#44C5E0` |
| Wave 3 | `--wb-wave-3` | 20% Ocean + 80% Teal | `#1D9CC8` | `#3AB5DB` |
| Wave 4 | `--wb-wave-4` | 60% Ocean + 40% Teal | `#1A82C5` | `#3399E0` |
| Wave 5 | `--wb-wave-5` | 40% Deep + 60% Ocean | `#1255A9` | `#2A74D0` |
| Wave 6 | `--wb-wave-6` | 80% Deep + 20% Ocean | `#0E46A1` | `#2268C2` |
| Wave 7 | `--wb-wave-7` | 20% Navy + 80% Deep | `#0A3786` | `#1858B0` |
| Wave 8 | `--wb-wave-8` | 60% Navy + 40% Deep | `#08306E` | `#0F3F8A` |

Hex values for the derived shades are approximate. The `color-mix()` formulas are the source of truth.

## CSS

```css
:root {
  --wb-ocean: #1565C0;
  --wb-aqua:  #56D4EE;
  --wb-teal:  #1FA9C9;
  --wb-deep:  #0B3D91;
  --wb-navy:  #072A63;
}

/* Dark mode: follows the system setting */
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) {
    --wb-ocean: #2E7FE0;
    --wb-aqua:  #8CE8F9;
    --wb-teal:  #35C2DE;
    --wb-deep:  #1A5DB8;
    --wb-navy:  #0C2D66;
  }
}

/* Dark mode: manual toggle */
:root[data-theme="dark"] {
  --wb-ocean: #2E7FE0;
  --wb-aqua:  #8CE8F9;
  --wb-teal:  #35C2DE;
  --wb-deep:  #1A5DB8;
  --wb-navy:  #0C2D66;
}

/* Derived shades */
:root {
  --wb-wave-1: color-mix(in srgb, var(--wb-teal) 40%, var(--wb-aqua));
  --wb-wave-2: color-mix(in srgb, var(--wb-teal) 80%, var(--wb-aqua));
  --wb-wave-3: color-mix(in srgb, var(--wb-ocean) 20%, var(--wb-teal));
  --wb-wave-4: color-mix(in srgb, var(--wb-ocean) 60%, var(--wb-teal));
  --wb-wave-5: color-mix(in srgb, var(--wb-deep) 40%, var(--wb-ocean));
  --wb-wave-6: color-mix(in srgb, var(--wb-deep) 80%, var(--wb-ocean));
  --wb-wave-7: color-mix(in srgb, var(--wb-navy) 20%, var(--wb-deep));
  --wb-wave-8: color-mix(in srgb, var(--wb-navy) 60%, var(--wb-deep));
}
```

## Usage guidelines

- Reference the CSS tokens in components. Do not hardcode hex values, or dark mode will not apply.
- Put UI text on Navy, Deep or Ocean surfaces in white or Aqua, and on light surfaces in Navy.
- Aqua is an accent. Use it sparingly for highlights, focus states and key figures such as the current meter reading.
- Check contrast (WCAG AA, 4.5:1 for body text) whenever a token is used as a text or background color.
- Status colors (success, warning, error) are not part of the logo palette. Define them separately and keep them distinct from Teal and Aqua.

## Logo mapping

| Logo element | Token |
|---|---|
| Droplet body | `--wb-ocean` |
| Waves (far to near) | Aqua, Wave 1 to Wave 8, Navy |
| Meter disc | `--wb-navy` |
| Meter ring, needle and hub | `--wb-aqua` |
| Meter ticks | `--wb-teal` |
