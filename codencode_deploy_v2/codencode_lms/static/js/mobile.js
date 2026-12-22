/* On phones every table shows each row as a card (see mobile.css).
   This gives each cell its column name so the card can show it. */
(function () {
  function label(table) {
    const heads = table.tHead ? [...table.tHead.rows[0].cells] : [];
    if (heads.length < 2 || table.closest('.no-cards')) return;
    const names = [];
    for (const th of heads) for (let i = 0; i < (th.colSpan || 1); i++) names.push(th.textContent.trim());
    table.classList.add('m-cards');
    for (const body of table.tBodies) {
      for (const tr of body.rows) {
        const cells = [...tr.cells];
        if (cells.length === 1 && cells[0].colSpan > 1) { tr.classList.add('m-full'); continue; }
        let col = 0, titled = false;
        for (const td of cells) {
          const name = names[col] || '';
          td.setAttribute('data-label', name);
          td.classList.toggle('m-num', name === '#');
          // The first real column becomes the card's heading.
          const title = !titled && name !== '#' && !td.querySelector('input[type=checkbox]');
          td.classList.toggle('m-title', title);
          titled = titled || title;
          col += td.colSpan || 1;
        }
      }
    }
  }
  let queued = false;
  const run = () => { queued = false; document.querySelectorAll('table').forEach(label); };
  const later = () => { if (!queued) { queued = true; requestAnimationFrame(run); } };
  new MutationObserver(later).observe(document.documentElement, {childList: true, subtree: true, characterData: true});
  document.addEventListener('DOMContentLoaded', run);

  // Admin: below 1180px the chosen student or teacher shows under the list, so bring it into view.
  const stacked = () => matchMedia('(max-width: 1180px)').matches;
  for (const [fn, box] of [['selectStudent', 'student-detail'], ['showTeacherDetail', 'teacher-detail']]) {
    const original = window[fn];
    if (typeof original !== 'function') continue;
    window[fn] = function (...args) {
      const result = original.apply(this, args);
      if (stacked()) Promise.resolve(result).then(() => setTimeout(() => document.getElementById(box)?.scrollIntoView({behavior: 'smooth', block: 'start'}), 250));   // let the details draw first
      return result;
    };
  }
})();
