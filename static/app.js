"use strict";

for (const el of document.querySelectorAll("[data-submit]")) {
  el.addEventListener("change", () => el.form.requestSubmit());
}
document.addEventListener("submit", (event) => {
  const question = event.submitter?.dataset.confirm || event.target.dataset.confirm;
  if (question && !window.confirm(question)) event.preventDefault();
});
document.querySelector("#reveal")?.addEventListener("click", (event) => {
  const password = document.querySelector("#pass");
  password.type = password.type === "password" ? "text" : "password";
  event.currentTarget.textContent = password.type === "password" ? "Показать" : "Скрыть";
});

const task = document.querySelector("#task");
if (task) {
  const chosen = document.querySelector("#chosen");
  const options = document.querySelector("#options");
  const toggle = document.querySelector("#examples");
  const preview = document.querySelector("#preview");
  const send = document.querySelector("#send");
  const choices = [...options.querySelectorAll("button")];
  const hint = preview.innerText;

  function show(open) {
    options.hidden = !open;
    toggle.setAttribute("aria-expanded", String(open));
  }
  function update(option) {
    chosen.value = option?.dataset.id || "";
    const data = (option || preview).dataset;
    send.disabled = !task.value.trim() || !data.name;
    if (!task.value.trim()) preview.textContent = hint;
    else if (!data.name) preview.textContent = "Выберите доступную услугу из списка.";
    else preview.textContent = data.name + "\nОриентир " + data.price;
  }
  function select(option) {
    if (!option) return;
    task.value = option.dataset.task;
    update(option);
    show(false);
    task.focus();
  }
  toggle.onclick = () => show(options.hidden);
  task.addEventListener("click", () => show(!task.value));
  task.addEventListener("input", () => {
    show(false);
    update(null);
  });
  for (const option of choices) option.onclick = () => select(option);
  for (const button of document.querySelectorAll("[data-pick]")) {
    button.onclick = () => select(choices.find((o) => o.dataset.id === button.dataset.pick));
  }
  document.addEventListener("click", (e) => {
    if (!e.target.closest(".entry")) show(false);
  });
  document.querySelector(".entry").addEventListener("focusout", (e) => {
    if (e.relatedTarget && !e.currentTarget.contains(e.relatedTarget)) show(false);
  });
  document.querySelector(".entry").addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      show(false);
      task.focus();
    }
    if (["ArrowDown", "ArrowUp"].includes(e.key) && choices.length) {
      e.preventDefault();
      show(true);
      const i = choices.indexOf(document.activeElement);
      const next = e.key === "ArrowDown" ? i + 1 : i < 0 ? choices.length - 1 : i - 1;
      choices[(next + choices.length) % choices.length].focus();
    }
  });
  update(null);
  window.addEventListener("pageshow", () => update(choices.find((o) => o.dataset.id === chosen.value)));
}
