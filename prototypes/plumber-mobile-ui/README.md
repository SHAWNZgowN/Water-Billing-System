# Plumber mobile UI prototype

Throwaway visual prototype for issue #52. It explores four Material-inspired, government-centric mobile directions for meter readers. The default combined direction is `civic-utility`:

- `civic-utility`: A + B combined — municipal navy, cream, and gold with a utility route console and bottom navigation.
- `civic`: municipal navy, cream, and gold with a formal route brief.
- `utility`: teal, copper, and sand with a compact operations console.
- `briefing`: slate, indigo, and coral with an editorial field brief.

Run it from the repository root with:

```powershell
python -m http.server 8000 -d prototypes/plumber-mobile-ui
```

Open `http://127.0.0.1:8000/?variant=civic-utility` and switch variants from the floating bottom bar. In the combined direction, tap a route stop for details, capture and validate a reading, toggle offline mode, sync the queue, and open reading history. The prototype keeps state in memory only. The **State** control exposes the complete current state after every interaction and variant switch.
