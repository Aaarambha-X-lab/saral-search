/* Page editor — drag widgets from the palette into zones.
 *
 * Vanilla, no build step. The repo's standing convention: a deployment that
 * needs npm on the server is a deployment that breaks on the server.
 *
 * Built with createElement/textContent throughout, NEVER innerHTML. Widget
 * payloads, headlines, zone names and trigger keys all come from the database,
 * so they are untrusted — a banner whose headline contained markup would
 * otherwise inject it into this screen. Same rule the old inspector.html
 * recorded, for the same reason.
 *
 * The palette offers only what the focused zone allows, so an invalid drop
 * cannot be started. That is an affordance, not a control: views/editor.save
 * re-checks every widget against the template server-side.
 */
(function () {
  "use strict";

  var SCHEMAS = window.WORKBENCH.schemas;
  var ALLOWED = window.WORKBENCH.zones;
  var PICKER_URL = window.WORKBENCH.pickerUrl;

  var form = document.getElementById("pageform");
  var zonesInput = document.getElementById("zones-input");
  var paletteItems = document.getElementById("palette-items");
  var paletteHint = document.getElementById("palette-hint");
  var focusedZone = null;

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text; // never innerHTML
    return node;
  }

  /* ---- chips ---------------------------------------------------------- */

  function label(payload) {
    var keys = ["headline", "title", "field"];
    for (var i = 0; i < keys.length; i++) {
      if (payload[keys[i]]) return payload.type + ": " + payload[keys[i]];
    }
    if (payload.doc_ids && payload.doc_ids.length) {
      return payload.type + ": " + payload.doc_ids.length + " product(s)";
    }
    return payload.type;
  }

  function makeChip(payload) {
    var chip = el("div", "chip");
    chip.draggable = true;
    chip.dataset.payload = JSON.stringify(payload);
    chip.append(el("span", "kind", label(payload)));

    var remove = el("button", "x", "✕");
    remove.type = "button";
    remove.title = "remove";
    remove.addEventListener("click", function (e) {
      e.stopPropagation();
      chip.remove();
      sync();
    });
    chip.append(remove);

    // Click to configure. The dialog is where S4's fields live.
    chip.addEventListener("click", function () {
      openWidgetDialog(JSON.parse(chip.dataset.payload), function (updated) {
        chip.dataset.payload = JSON.stringify(updated);
        chip.replaceChildren(el("span", "kind", label(updated)), remove);
        sync();
      });
    });

    chip.addEventListener("dragstart", function (e) {
      e.dataTransfer.setData("text/plain", JSON.stringify({ move: true }));
      chip.classList.add("dragging");
    });
    chip.addEventListener("dragend", function () {
      chip.classList.remove("dragging");
      sync();
    });
    return chip;
  }

  /* ---- zones ---------------------------------------------------------- */

  function zoneOf(node) {
    return node.closest("section.zone");
  }

  function focusZone(section) {
    document.querySelectorAll("section.zone").forEach(function (s) {
      s.classList.toggle("focused", s === section);
    });
    focusedZone = section ? section.dataset.zone : null;
    renderPalette();
  }

  function afterElement(container, y) {
    var chips = Array.prototype.slice.call(
      container.querySelectorAll(".chip:not(.dragging)")
    );
    return chips.reduce(
      function (closest, child) {
        var box = child.getBoundingClientRect();
        var offset = y - box.top - box.height / 2;
        if (offset < 0 && offset > closest.offset) {
          return { offset: offset, element: child };
        }
        return closest;
      },
      { offset: Number.NEGATIVE_INFINITY, element: null }
    ).element;
  }

  document.querySelectorAll("section.zone").forEach(function (section) {
    var drop = section.querySelector(".drop");
    section.addEventListener("click", function () {
      focusZone(section);
    });

    drop.addEventListener("dragover", function (e) {
      e.preventDefault();
      drop.classList.add("over");
      var dragging = document.querySelector(".chip.dragging");
      if (!dragging) return;
      var next = afterElement(drop, e.clientY);
      if (next) drop.insertBefore(dragging, next);
      else drop.appendChild(dragging);
    });
    drop.addEventListener("dragleave", function () {
      drop.classList.remove("over");
    });
    drop.addEventListener("drop", function (e) {
      e.preventDefault();
      drop.classList.remove("over");
      var raw = e.dataTransfer.getData("text/plain");
      if (!raw) return;
      var data = JSON.parse(raw);
      if (data.move) {
        sync();
        return; // an existing chip was reordered or moved by dragover
      }
      // A new widget from the palette. Refuse it here as well as hiding it:
      // a drop can be synthesised.
      if ((ALLOWED[drop.dataset.zone] || []).indexOf(data.type) === -1) return;
      var payload = { type: data.type };
      openWidgetDialog(payload, function (created) {
        drop.appendChild(makeChip(created));
        sync();
      });
    });
  });

  /* ---- palette -------------------------------------------------------- */

  function renderPalette() {
    paletteItems.replaceChildren();
    // Before a zone is picked, show every widget type DIMMED rather than an empty
    // panel. An empty panel teaches nothing: a merchandiser opening this screen
    // could not tell whether the product has two widget types or twenty.
    var allowed = focusedZone ? (ALLOWED[focusedZone] || []) : [];
    if (!focusedZone) {
      paletteHint.textContent = "Click a zone to see which of these it accepts.";
    } else {
      paletteHint.textContent = allowed.length
        ? "Allowed in “" + focusedZone + "” — drag one in:"
        : "“" + focusedZone + "” accepts no widget types yet.";
    }

    Object.keys(SCHEMAS).sort().forEach(function (type) {
      var ok = allowed.indexOf(type) !== -1;
      var item = el("div", "item" + (ok ? "" : " off"), type);
      item.draggable = ok;
      item.title = !focusedZone
        ? "pick a zone to see whether " + type + " is allowed there"
        : ok
          ? "drag into " + focusedZone
          : type + " is not allowed in " + focusedZone;
      if (ok) {
        item.addEventListener("dragstart", function (e) {
          e.dataTransfer.setData("text/plain", JSON.stringify({ type: type }));
        });
      }
      paletteItems.append(item);
    });
  }

  /* ---- widget dialog (S4) --------------------------------------------- */

  var dialog = document.getElementById("wdialog");
  var dialogTitle = document.getElementById("wdialog-title");
  var dialogFields = document.getElementById("wdialog-fields");
  var pendingCommit = null;

  function openWidgetDialog(payload, commit) {
    var spec = SCHEMAS[payload.type] || [];
    dialogTitle.textContent = payload.type;
    dialogFields.replaceChildren();

    spec.forEach(function (field) {
      var wrap = el("label", null, field.label + (field.required ? " *" : ""));
      var input;
      if (field.kind === "list" || field.kind === "textarea") {
        input = el("textarea");
        input.rows = field.kind === "list" ? 4 : 6;
        var value = payload[field.name];
        input.value = Array.isArray(value) ? value.join("\n") : value || "";
      } else {
        input = el("input");
        if (field.kind === "number") input.type = "number";
        input.step = "any";
        input.value = payload[field.name] === undefined ? "" : payload[field.name];
      }
      input.name = field.name;
      input.dataset.kind = field.kind;
      wrap.append(input);
      if (field.help) wrap.append(el("span", null, field.help));

      if (field.picker) {
        var pick = el("button", "ghost", "Find products…");
        pick.type = "button";
        pick.addEventListener("click", function () {
          openPicker(function (docId) {
            input.value = (input.value ? input.value + "\n" : "") + docId;
          });
        });
        wrap.append(pick);
      }
      dialogFields.append(wrap);
    });

    pendingCommit = function () {
      var next = { type: payload.type };
      var problems = [];
      spec.forEach(function (field) {
        var input = dialogFields.querySelector("[name='" + field.name + "']");
        var raw = input.value.trim();
        if (field.kind === "list") {
          var items = raw
            .split("\n")
            .map(function (s) { return s.trim(); })
            .filter(Boolean);
          if (items.length) next[field.name] = items;
          else if (field.required) problems.push(field.label + " needs at least one entry");
        } else if (field.kind === "number") {
          if (raw !== "") next[field.name] = parseFloat(raw);
          else if (field.required) problems.push(field.label + " is required");
        } else if (raw !== "") {
          next[field.name] = raw;
        } else if (field.required) {
          problems.push(field.label + " is required");
        }
      });
      if (problems.length) {
        var box = el("div", "errors", problems.join("; "));
        dialogFields.append(box);
        return false;
      }
      commit(next);
      return true;
    };
    dialog.showModal();
  }

  document.getElementById("wdialog-save").addEventListener("click", function () {
    if (pendingCommit && pendingCommit()) dialog.close();
  });
  document.getElementById("wdialog-cancel").addEventListener("click", function () {
    dialog.close();
  });

  /* ---- product picker -------------------------------------------------- */

  var pdialog = document.getElementById("pdialog");
  var presults = document.getElementById("pdialog-results");
  var onPick = null;

  function openPicker(callback) {
    onPick = callback;
    presults.replaceChildren();
    pdialog.showModal();
  }

  document.getElementById("pdialog-go").addEventListener("click", function () {
    var term = document.getElementById("pdialog-q").value.trim();
    if (!term) return;
    presults.replaceChildren(el("p", "none", "searching…"));
    fetch(PICKER_URL + "&q=" + encodeURIComponent(term))
      .then(function (r) { return r.json(); })
      .then(function (data) {
        presults.replaceChildren();
        if (data.error) {
          presults.append(el("p", "errors", data.error));
          return;
        }
        if (!data.results.length) {
          presults.append(el("p", "none", "no products matched"));
          return;
        }
        data.results.forEach(function (hit) {
          var row = el("div", "picker-hit");
          if (hit.image) {
            var img = document.createElement("img");
            img.src = hit.image;
            img.alt = "";
            row.append(img);
          }
          row.append(el("span", null, hit.title), el("span", "pid", hit.doc_id));
          row.addEventListener("click", function () {
            if (onPick) onPick(hit.doc_id);
            row.style.opacity = ".4";
          });
          presults.append(row);
        });
      })
      .catch(function (err) {
        presults.replaceChildren(el("p", "errors", String(err)));
      });
  });
  document.getElementById("pdialog-close").addEventListener("click", function () {
    pdialog.close();
  });

  /* ---- serialise ------------------------------------------------------- */

  function sync() {
    var out = {};
    document.querySelectorAll("section.zone").forEach(function (section) {
      var name = section.dataset.zone;
      var chips = section.querySelectorAll(".chip");
      // Order WITHIN a zone is the merchandiser's intent and is preserved.
      out[name] = Array.prototype.map.call(chips, function (chip) {
        return JSON.parse(chip.dataset.payload);
      });
    });
    zonesInput.value = JSON.stringify(out);
  }

  // Server-rendered chips need their handlers attached.
  document.querySelectorAll(".chip").forEach(function (existing) {
    var payload = JSON.parse(existing.dataset.payload);
    existing.replaceWith(makeChip(payload));
  });

  form.addEventListener("submit", sync);
  sync();
  renderPalette();
})();
