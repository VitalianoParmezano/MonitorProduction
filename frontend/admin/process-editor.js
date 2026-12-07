// process-editor.js — редактор техпроцесу моделі: впорядкований список техоперацій.
// Дії: ↑, ↓, додати, прибрати, скопіювати з іншої моделі (без норм).

export function createProcessEditor(container, allOperations) {
  let operations = [];
  let onchange = null;

  function emit() {
    if (onchange) onchange(operations.slice());
  }

  function render() {
    container.textContent = "";

    const list = document.createElement("div");
    operations.forEach((opId, idx) => {
      const op = allOperations.find((o) => o.id === opId);
      const row = document.createElement("div");
      row.className = "editor-row";

      const pos = document.createElement("span");
      pos.className = "pos";
      pos.textContent = String(idx + 1);

      const name = document.createElement("span");
      name.className = "name";
      name.textContent = op ? op.name : `#${opId}`;

      const up = document.createElement("button");
      up.textContent = "↑";
      up.disabled = idx === 0;
      up.addEventListener("click", () => move(idx, idx - 1));

      const down = document.createElement("button");
      down.textContent = "↓";
      down.disabled = idx === operations.length - 1;
      down.addEventListener("click", () => move(idx, idx + 1));

      const remove = document.createElement("button");
      remove.textContent = "Прибрати";
      remove.addEventListener("click", () => {
        operations.splice(idx, 1);
        render();
        emit();
      });

      row.append(pos, name, up, down, remove);
      list.appendChild(row);
    });
    container.appendChild(list);

    const available = allOperations.filter((o) => !operations.includes(o.id));
    if (available.length > 0) {
      const wrap = document.createElement("div");
      wrap.className = "row";
      wrap.style.marginTop = "10px";
      const sel = document.createElement("select");
      available.forEach((o) => {
        const opt = document.createElement("option");
        opt.value = String(o.id);
        opt.textContent = o.name;
        sel.appendChild(opt);
      });
      const addBtn = document.createElement("button");
      addBtn.textContent = "Додати";
      addBtn.addEventListener("click", () => {
        operations.push(parseInt(sel.value, 10));
        render();
        emit();
      });
      wrap.append(sel, addBtn);
      container.appendChild(wrap);
    }
  }

  function move(from, to) {
    if (to < 0 || to >= operations.length) return;
    const [x] = operations.splice(from, 1);
    operations.splice(to, 0, x);
    render();
    emit();
  }

  return {
    setOperations(arr) {
      operations = arr.slice();
      render();
    },
    getOperations() {
      return operations.slice();
    },
    setOnChange(fn) {
      onchange = fn;
    },
  };
}
