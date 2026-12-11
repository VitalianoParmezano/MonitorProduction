// process-editor.js — редактор техпроцесу моделі: впорядкований список техоперацій.
// Дії: ↑, ↓, додати, прибрати, скопіювати з іншої моделі (без норм),
// а також PDF-інструкція до пари «модель + техоперація»
// (handlers.onUploadInstruction / handlers.onDeleteInstruction).

export function createProcessEditor(container, allOperations, handlers = {}) {
  let operations = [];
  let instructions = {}; // id_tech_operation → посилання на PDF-інструкцію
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
      const instruction = renderInstruction(opId);
      if (instruction) row.appendChild(instruction);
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

  // Блок інструкції в рядку техоперації: посилання на наявний PDF або
  // завантаження нового. Помилки показуємо тут, щоб не губити контекст рядка.
  function renderInstruction(opId) {
    if (!handlers.onUploadInstruction && !handlers.onDeleteInstruction) return null;

    const wrap = document.createElement("div");
    wrap.className = "editor-instruction";
    const url = instructions[opId];

    if (url) {
      const link = document.createElement("a");
      link.href = url;
      link.target = "_blank";
      link.rel = "noopener";
      link.textContent = "Інструкція (PDF)";

      const hint = document.createElement("span");
      hint.className = "hint";

      const removeBtn = document.createElement("button");
      removeBtn.textContent = "Прибрати інструкцію";
      removeBtn.addEventListener("click", async () => {
        removeBtn.disabled = true;
        hint.textContent = "";
        try {
          const removed = await handlers.onDeleteInstruction(opId);
          if (removed === false) {
            removeBtn.disabled = false; // скасовано в діалозі
            return;
          }
          delete instructions[opId];
          render();
        } catch (e) {
          hint.textContent = e.message;
          removeBtn.disabled = false;
        }
      });

      wrap.append(link, removeBtn, hint);
      return wrap;
    }

    const label = document.createElement("label");
    label.textContent = "Інструкція (PDF) ";
    const input = document.createElement("input");
    input.type = "file";
    input.accept = "application/pdf";
    label.appendChild(input);

    const hint = document.createElement("span");
    hint.className = "hint";

    const uploadBtn = document.createElement("button");
    uploadBtn.textContent = "Завантажити";
    uploadBtn.addEventListener("click", async () => {
      const file = input.files && input.files[0];
      if (!file) {
        hint.textContent = "Оберіть PDF-файл";
        return;
      }
      uploadBtn.disabled = true;
      input.disabled = true;
      hint.textContent = "Завантаження…";
      try {
        const res = await handlers.onUploadInstruction(opId, file);
        if (res && res.instruction_url) instructions[opId] = res.instruction_url;
        render();
      } catch (e) {
        uploadBtn.disabled = false;
        input.disabled = false;
        hint.textContent = e.message;
      }
    });

    wrap.append(label, uploadBtn, hint);
    return wrap;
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
    // instructions: [{id_tech_operation, instruction_url}, ...]
    setInstructions(list) {
      instructions = {};
      for (const item of list || []) {
        if (item && item.instruction_url) instructions[item.id_tech_operation] = item.instruction_url;
      }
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
