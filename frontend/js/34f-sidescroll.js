  // The sidebar stays where it was when the page is drawn again (#367). Each render builds a new list, which starts at the top:
  // clicking a Bot further down, or a reply arriving, made the list jump and looked like the Bots had changed order.
  // The order itself never follows clicks: it is the user's own arrangement (drag and drop, 已釘選 first).
  function sideScrollKeep() {
    const before = document.querySelector('.side-scroll'), y = before ? before.scrollTop : 0;
    return () => {
      const now = document.querySelector('.side-scroll');
      if (now && now !== before && y) now.scrollTop = y;
    };
  }
