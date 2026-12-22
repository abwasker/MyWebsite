/* Eye Speed Trainer: a highlight that jumps across a page of text that stays still.
 * Scope: [[Eye Speed Trainer]].
 *
 * - The reader's place is a WORD index (`pos`). Lines, groups and pages are worked
 *   out from the text as displayed and rebuilt whenever the layout changes, so
 *   changing a setting never loses the place and a group never spans two lines.
 * - A group stays lit for exactly words / wpm. The Speed Reader adds pauses for long
 *   words and punctuation; this page does not, so the number shown is the real pace.
 * - Only one page of words is in the document at a time, so long texts stay fast.
 * - Pasted text is only ever inserted with textContent, never as HTML.
 */
(function () {
  "use strict";

  const STORAGE_KEY = "eyeSpeedTrainer.settings.v1";
  const PAGE_TURN_MS = 600;     // time for the eyes to return to the top
  const MAX_PAGE_WORDS = 1000;  // more than the smallest text can fit

  const RANGES = {
    wpm:   { min: 50, max: 1500, start: 250 },
    group: { min: 1,  max: 5,    start: 2 },
    size:  { min: 14, max: 36,   start: 22 },
    // A phone's lines are short already, so use all of them there.
    width: { min: 30, max: 100,  start: window.innerWidth < 600 ? 100 : 75 },
  };
  const LABELS = {
    wpm:   (v) => v + " wpm",
    group: (v) => v + (v === 1 ? " word" : " words"),
    size:  (v) => v + " px",
    width: (v) => v + "%",
  };

  const SAMPLE =
    "Welcome to the Eye Speed Trainer. Press Play and let your eyes follow the highlight as it " +
    "jumps along each line. The page itself never moves, so your eyes do all the traveling.\n\n" +
    "When you read, your eyes don't glide. They make quick jumps and rest briefly between them, " +
    "and they don't stop on every word. That is why the highlight covers two words to begin with. " +
    "Widen it to practice longer jumps, or narrow it for shorter, quicker ones.\n\n" +
    "At the end of a line, let your eyes sweep straight back to the start of the next one. When " +
    "the page is full it turns, and the highlight waits a moment at the top for you to catch up.\n\n" +
    "Start at a comfortable pace and raise it a little at a time. If you reach the end of a " +
    "paragraph and can't say what it was about, slow down again. A wider line makes your eyes " +
    "travel further, and larger text gives them a bigger target. When you're ready, paste in " +
    "something you actually want to read.";

  const $ = (id) => document.getElementById(id);
  const page = $("etPage"), box = $("etBox"), wordsEl = $("etWords");
  const textInput = $("etText"), playBtn = $("etPlay");

  const settings = { style: "box" };
  Object.keys(RANGES).forEach((key) => { settings[key] = RANGES[key].start; });

  let words = [];        // { text, startsParagraph }
  let loadedText = null;
  let pos = 0;           // the reader's place
  let pageStart = 0;     // first word on this page
  let spans = [];        // the words on this page, in order
  let lines = [];        // first word index of each line on this page
  let groups = [];       // { from, to }, inclusive word indexes
  let earlier = [];      // starts of pages already turned, valid for this layout only
  let playing = false, finished = false, timer = null, due = 0;

  /* ---- settings ---- */

  function clamp(key, value) {
    const r = RANGES[key];
    const n = Math.round(Number(value));
    return Number.isFinite(n) ? Math.min(r.max, Math.max(r.min, n)) : r.start;
  }

  function loadSettings() {
    try {
      const saved = JSON.parse(localStorage.getItem(STORAGE_KEY)) || {};
      Object.keys(RANGES).forEach((key) => {
        if (typeof saved[key] === "number") settings[key] = clamp(key, saved[key]);
      });
      if (saved.style === "box" || saved.style === "contrast") settings.style = saved.style;
    } catch (e) { /* no storage, or damaged: keep the defaults */ }
  }

  function saveSettings() {
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(settings)); } catch (e) {}
  }

  const inputFor = (key) => $("et" + key[0].toUpperCase() + key.slice(1));

  function showSettings() {
    Object.keys(RANGES).forEach((key) => {
      inputFor(key).value = settings[key];
      $(inputFor(key).id + "Value").textContent = LABELS[key](settings[key]);
    });
    wordsEl.style.fontSize = settings.size + "px";
    wordsEl.style.width = settings.width + "%";
    page.classList.toggle("et-contrast", settings.style === "contrast");
    $("etStyles").querySelectorAll("button").forEach((b) => {
      b.setAttribute("aria-pressed", String(b.dataset.style === settings.style));
    });
  }

  function change(key, value) {
    settings[key] = key === "style" ? value : clamp(key, value);
    showSettings();
    saveSettings();
    if (key === "size" || key === "width") relayout();
    if (key === "group") { buildGroups(); draw(); }
    if (playing) schedule(0);
  }

  /* ---- text ---- */

  function parse(text) {
    const result = [];
    text.replace(/\r\n?/g, "\n").split(/\n\s*\n/).forEach((paragraph) => {
      paragraph.split(/\s+/).filter(Boolean).forEach((word, i) => {
        result.push({ text: word, startsParagraph: i === 0 });
      });
    });
    return result;
  }

  function loadText() {
    pause();
    loadedText = textInput.value;
    words = parse(loadedText);
    goToStart();
  }

  function goToStart() {
    finished = false;
    earlier = [];
    pos = 0;
    buildPage(0);
    draw();
  }

  /* ---- page, lines and groups ---- */

  function buildPage(start) {
    pageStart = start;
    spans = [];
    const content = document.createDocumentFragment();
    let paragraph = null;
    for (let i = start; i < Math.min(words.length, start + MAX_PAGE_WORDS); i++) {
      if (!paragraph || words[i].startsParagraph) {
        paragraph = document.createElement("p");
        content.append(paragraph);
      } else {
        paragraph.append(" ");
      }
      const span = document.createElement("span");
      span.textContent = words[i].text;
      paragraph.append(span);
      spans.push(span);
    }
    wordsEl.replaceChildren(content);

    // Cut at the first word that doesn't fit. Keep at least one, so a word taller
    // than the page can't stop the text from moving on.
    const limit = page.getBoundingClientRect().bottom - parseFloat(getComputedStyle(page).paddingBottom);
    let fits = spans.findIndex((span) => span.getBoundingClientRect().bottom > limit);
    if (fits === -1) fits = spans.length;
    fits = Math.max(fits, Math.min(1, spans.length));
    spans.splice(fits).forEach((span) => {
      const parent = span.parentNode;
      span.remove();
      if (!parent.querySelector("span")) parent.remove();
    });

    lines = [];
    let lastTop = null;
    spans.forEach((span, i) => {
      const top = span.offsetTop;
      if (lastTop === null || Math.abs(top - lastTop) > 2) lines.push(start + i);
      lastTop = top;
    });
    buildGroups();
  }

  const pageEnd = () => pageStart + spans.length - 1;

  function buildGroups() {
    groups = [];
    lines.forEach((from, i) => {
      const last = i + 1 < lines.length ? lines[i + 1] - 1 : pageEnd();
      for (let w = from; w <= last; w += settings.group) {
        groups.push({ from: w, to: Math.min(w + settings.group - 1, last) });
      }
    });
  }

  function relayout() {
    if (!words.length) return;
    earlier = [];
    buildPage(pageStart);
    while (pos > pageEnd()) buildPage(pageEnd() + 1);
    draw();
  }

  const currentGroup = () => groups.find((g) => pos >= g.from && pos <= g.to);

  function turnPage() {
    earlier.push(pageStart);
    pos = pageEnd() + 1;
    buildPage(pos);
  }

  function goTo(word) {
    pos = Math.max(0, Math.min(words.length - 1, word));
    if (pos < pageStart || pos > pageEnd()) {
      earlier = [];
      buildPage(pos);
    }
  }

  /* ---- drawing ---- */

  function draw() {
    const group = currentGroup();
    spans.forEach((span, i) => {
      const w = pageStart + i;
      span.classList.toggle("et-lit", !!group && w >= group.from && w <= group.to);
    });

    box.hidden = !group;
    if (group) {
      const origin = page.getBoundingClientRect();
      const first = spans[group.from - pageStart].getBoundingClientRect();
      const last = spans[group.to - pageStart].getBoundingClientRect();
      box.style.left = first.left - origin.left - page.clientLeft + "px";
      box.style.top = first.top - origin.top - page.clientTop + "px";
      box.style.width = last.right - first.left + "px";
      box.style.height = first.height + "px";
    }

    const total = words.length;
    const reached = group ? group.to + 1 : 0;
    $("etPosition").textContent = total
      ? (finished ? "Finished · " : "") + reached + " / " + total + " words"
      : "Paste some text to begin";
    $("etProgressFill").style.width = (total ? (reached / total) * 100 : 0) + "%";
    playBtn.textContent = playing ? "⏸ Pause" : "▶ Play";
    playBtn.disabled = !total && !textInput.value.trim();
  }

  /* ---- playing ---- */

  // Each step is timed from when the last one was DUE, not from when it ran, so
  // small timer delays don't add up and slow the pace.
  function schedule(extra) {
    clearTimeout(timer);
    const now = performance.now();
    if (extra === 0 || now - due > 250) due = now;
    const group = currentGroup();
    due += (group.to - group.from + 1) * 60000 / settings.wpm + (extra || 0);
    timer = setTimeout(step, Math.max(0, due - now));
  }

  function step() {
    const next = currentGroup().to + 1;
    if (next >= words.length) {
      finished = true;
      pause();
      return;
    }
    const turning = next > pageEnd();
    if (turning) turnPage(); else pos = next;
    draw();
    schedule(turning ? PAGE_TURN_MS : undefined);
  }

  function play() {
    // Text typed or pasted but not loaded is almost certainly what they meant.
    if (textInput.value !== loadedText) { loadText(); $("etPaste").open = false; }
    if (!words.length) return;
    if (finished) goToStart();
    playing = true;
    draw();
    schedule(0);
  }

  function pause() {
    playing = false;
    clearTimeout(timer);
    draw();
  }

  const togglePlay = () => (playing ? pause() : play());

  function restart() {
    pause();
    goToStart();
  }

  function moved() {
    finished = false;
    draw();
    if (playing) schedule(0);
  }

  function moveLine(direction) {
    if (!words.length) return;
    let line = lines.length - 1;
    while (line > 0 && lines[line] > pos) line--;
    const target = line + direction;
    if (target >= 0 && target < lines.length) {
      pos = lines[target];
    } else if (direction > 0) {
      if (pageEnd() + 1 >= words.length) return;
      turnPage();
    } else if (earlier.length) {
      buildPage(earlier.pop());
      pos = lines[lines.length - 1];
    } else {
      goTo(pageStart - 10);
    }
    moved();
  }

  /* ---- events ---- */

  $("etLoad").addEventListener("click", () => {
    loadText();
    if (words.length) $("etPaste").open = false;
  });
  textInput.addEventListener("input", draw);
  playBtn.addEventListener("click", togglePlay);
  $("etRestart").addEventListener("click", restart);
  $("etBack").addEventListener("click", () => moveLine(-1));
  $("etForward").addEventListener("click", () => moveLine(1));
  Object.keys(RANGES).forEach((key) => {
    inputFor(key).addEventListener("input", (e) => change(key, e.target.value));
  });
  $("etStyles").addEventListener("click", (e) => {
    const button = e.target.closest("button");
    if (button) change("style", button.dataset.style);
  });
  $("etProgress").addEventListener("click", (e) => {
    if (!words.length) return;
    const rect = $("etProgress").getBoundingClientRect();
    goTo(Math.round(((e.clientX - rect.left) / rect.width) * (words.length - 1)));
    moved();
  });

  // After a mouse click, let go of the button so Space means play/pause again.
  // Keyboard users (detail 0) keep their focus.
  $("eye-trainer-page").addEventListener("click", (e) => {
    const button = e.target.closest("button");
    if (button && e.detail > 0) button.blur();
  });

  document.addEventListener("keydown", (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const on = e.target;
    if (on.closest("textarea, a, button, summary")) return;
    const onSlider = on.matches("input");
    if (e.key === " ") { e.preventDefault(); if (!e.repeat) togglePlay(); }
    else if (e.key === "r" || e.key === "R") restart();
    else if (onSlider) return; // arrows belong to the slider
    else if (e.key === "ArrowLeft") { e.preventDefault(); moveLine(-1); }
    else if (e.key === "ArrowRight") { e.preventDefault(); moveLine(1); }
    else if (e.key === "ArrowUp") { e.preventDefault(); change("wpm", settings.wpm + 25); }
    else if (e.key === "ArrowDown") { e.preventDefault(); change("wpm", settings.wpm - 25); }
  });

  // A hidden tab's timers are slowed down, so the pace would be wrong.
  document.addEventListener("visibilitychange", () => {
    if (document.hidden && playing) pause();
  });

  /* ---- start ---- */

  loadSettings();
  showSettings();
  textInput.value = SAMPLE;
  loadText();

  new ResizeObserver(relayout).observe(page);
  // The site's font arrives after the first layout and changes every width.
  if (document.fonts) document.fonts.ready.then(relayout);
})();
