  // The sidebar stays where it was when the page is drawn again (#367). Each render builds a new list, which starts at the top:
  // clicking a Bot further down, or a reply arriving, made the list jump and looked like the Bots had changed order.
  // The order itself never follows clicks: it is the user's own arrangement (drag and drop, 已釘選 first).
  function sideScrollKeep() {
    const kept = ['.side-scroll', '.sidebar'].map(s => { const before = document.querySelector(s); return [s, before, before ? before.scrollTop : 0]; });  // on a low window the whole sidebar scrolls (style.css)
    return () => {
      for (const [s, before, y] of kept) { const now = document.querySelector(s); if (now && now !== before && y) now.scrollTop = y; }
    };
  }
