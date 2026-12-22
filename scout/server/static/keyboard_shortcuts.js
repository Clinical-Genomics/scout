// Keyboard shortcuts shared by all Scout pages, with an in-app summary opened by "?".
//
// Shortcuts are registered in one of two ways, and the summary lists exactly what is registered:
// - From a script: ScoutShortcuts.add("n", "Next page", handler)
// - From markup: <a href="..." data-shortcut="1" data-shortcut-description="Open IGV">.
//   Separate alternative keys with a comma: data-shortcut="/,s".
//   A link or button is clicked, a form field is focused. Disabled elements are skipped.
//   A button opening a modal focuses the modal's first field, one opening a collapse scrolls to it.
//
// Bindings use Mousetrap, which ignores key presses while typing in a form field.

const ScoutShortcuts = (function () {
  const GLOBAL_GROUP = "All pages";
  const PAGE_GROUP = "This page";
  const registered = [];

  function isRegistered(keys) {
    return registered.some((shortcut) => shortcut.keys.join() === keys.join());
  }

  /**
   * Bind a shortcut and list it in the summary. The first registration of a key wins.
   * @param {string|string[]} keys - Mousetrap key combination(s), e.g. "n" or ["v", "mod+v"]
   * @param {string} description - Text shown in the summary
   * @param {function} handler - Called with the keyboard event; return false to prevent the default
   * @param {string} [group] - Summary section, defaults to "This page"
   */
  function add(keys, description, handler, group = PAGE_GROUP) {
    keys = Array.isArray(keys) ? keys : [keys];
    if (isRegistered(keys)) {
      return;
    }
    registered.push({ keys: keys, description: description, group: group });
    Mousetrap.bind(keys, handler);
  }

  function isUsable(element) {
    return !(
      element.disabled ||
      element.classList.contains("disabled") ||
      element.getAttribute("aria-disabled") === "true"
    );
  }

  /** After a markup shortcut clicked a Bootstrap toggle, bring what it opened into reach. */
  function revealToggleTarget(element) {
    const selector = element.dataset.bsTarget || element.getAttribute("href");
    const target = selector && selector.startsWith("#") ? document.querySelector(selector) : null;
    if (target === null) {
      return;
    }
    if (element.dataset.bsToggle === "modal") {
      target.addEventListener(
        "shown.bs.modal",
        () => target.querySelector("textarea, input:not([type=hidden]), select")?.focus(),
        { once: true },
      );
    } else if (element.dataset.bsToggle === "collapse") {
      element.scrollIntoView({ block: "start", behavior: "smooth" });
    }
  }

  /** Register every element carrying a data-shortcut attribute. */
  function addFromMarkup() {
    document.querySelectorAll("[data-shortcut]").forEach((element) => {
      if (!isUsable(element)) {
        return;
      }
      const description =
        element.dataset.shortcutDescription || element.title || element.textContent.trim();
      add(element.dataset.shortcut.split(","), description, function () {
        if (element.matches("input, textarea, select")) {
          element.scrollIntoView({ block: "center" });
          element.focus();
        } else {
          element.click();
          revealToggleTarget(element);
        }
        return false; // do not type the key into a field that just received focus
      });
    });
  }

  const KEY_LABELS = {
    mod: /Mac|iPhone|iPad/.test(navigator.platform) ? "⌘" : "Ctrl",
    shift: "Shift",
    alt: "Alt",
    escape: "Esc",
    space: "Space",
  };

  function keyElement(combination) {
    const wrapper = document.createElement("span");
    combination.split("+").forEach((part, index) => {
      if (index > 0) {
        wrapper.append(" + ");
      }
      // Mousetrap binds an upper-case letter to Shift + letter
      const labels = /^[A-Z]$/.test(part) ? [KEY_LABELS.shift, part] : [KEY_LABELS[part] || part];
      labels.forEach((label, labelIndex) => {
        if (labelIndex > 0) {
          wrapper.append(" + ");
        }
        const kbd = document.createElement("kbd");
        kbd.textContent = label;
        wrapper.append(kbd);
      });
    });
    return wrapper;
  }

  function summaryTable() {
    const container = document.createElement("div");
    [PAGE_GROUP, GLOBAL_GROUP].forEach((group) => {
      const shortcuts = registered.filter((shortcut) => shortcut.group === group);
      if (shortcuts.length === 0) {
        return;
      }
      const heading = document.createElement("h6");
      heading.className = "mt-2";
      heading.textContent = group;
      const table = document.createElement("table");
      table.className = "table table-sm mb-3";
      const tbody = table.createTBody();
      shortcuts.forEach((shortcut) => {
        const row = tbody.insertRow();
        const keysCell = row.insertCell();
        keysCell.className = "text-nowrap";
        keysCell.style.width = "30%";
        shortcut.keys.forEach((combination, index) => {
          if (index > 0) {
            keysCell.append(" or ");
          }
          keysCell.append(keyElement(combination));
        });
        row.insertCell().textContent = shortcut.description;
      });
      container.append(heading, table);
    });
    return container;
  }

  let modal = null;
  let modalBody = null;

  /** Open the shortcut summary. The table is rebuilt each time, so late registrations show. */
  function show() {
    if (modal === null) {
      const element = document.createElement("div");
      element.className = "modal fade";
      element.id = "keyboard-shortcuts-modal";
      element.tabIndex = -1;
      element.setAttribute("aria-labelledby", "keyboard-shortcuts-title");
      element.setAttribute("aria-hidden", "true");
      element.innerHTML = `
        <div class="modal-dialog modal-dialog-scrollable">
          <div class="modal-content">
            <div class="modal-header">
              <h5 class="modal-title" id="keyboard-shortcuts-title">
                <span class="fa-regular fa-keyboard me-2"></span>Keyboard shortcuts
              </h5>
              <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Close"></button>
            </div>
            <div class="modal-body"></div>
            <div class="modal-footer text-muted small justify-content-start">
              Shortcuts are inactive while typing in a text field.
            </div>
          </div>
        </div>`;
      document.body.append(element);
      modalBody = element.querySelector(".modal-body");
      modal = new bootstrap.Modal(element);
    }
    modalBody.replaceChildren(summaryTable());
    modal.show();
  }

  add("?", "Show keyboard shortcuts", () => show(), GLOBAL_GROUP);
  addFromMarkup();

  return { add: add, show: show };
})();
