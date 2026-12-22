// quiz("#id", [{ask, options, answer, why: {option: text}}]). Wrong picks explain themselves and allow another go.
function quiz(selector, questions) {
  const root = document.querySelector(selector);
  const score = document.createElement("p");
  score.setAttribute("role", "status");
  let done = 0, first = 0;
  for (const item of questions) {
    const box = document.createElement("div"), ask = document.createElement("p");
    const opts = document.createElement("div"), why = document.createElement("p");
    box.className = "q"; opts.className = "opts"; why.className = "why";
    why.setAttribute("role", "status");
    ask.textContent = item.ask;
    let tries = 0, solved = false;
    for (const option of item.options) {
      const button = document.createElement("button");
      button.type = "button"; button.textContent = option;
      button.onclick = () => {
        if (solved || button.dataset.mark) return;
        tries++;
        why.textContent = item.why[option];
        solved = option === item.answer;
        button.dataset.mark = solved ? "right" : "wrong";
        if (!solved) return;
        done++; if (tries === 1) first++;
        if (done === questions.length) score.textContent = `${first} of ${done} right first time.`;
      };
      opts.append(button);
    }
    box.append(ask, opts, why); root.append(box);
  }
  root.append(score);
}
