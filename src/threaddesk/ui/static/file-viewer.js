/* All document content stays inert, including spreadsheet formulas and markup. */
window.ThreadDeskFileViewer = (result, find, t, button) => {
  const {record, kind, text} = result;
  const body = find("file-body"), tools = find("file-tools");
  body.querySelectorAll("audio,video").forEach(media => media.pause());
  body.replaceChildren();
  tools.replaceChildren();
  body.scrollTo(0, 0);
  const size = new Intl.NumberFormat(document.documentElement.lang || "de", {
    maximumFractionDigits: 1, style: "unit", unit: record.size >= 1048576 ? "megabyte" : record.size >= 1024 ? "kilobyte" : "byte",
  }).format(record.size / (record.size >= 1048576 ? 1048576 : record.size >= 1024 ? 1024 : 1));
  find("file-caption").textContent = [record.logical_path || record.origin_path, size,
    result.truncated && t("truncated")].filter(Boolean).join(" · ");
  if (kind === "text") {
    const pre = document.createElement("pre");
    pre.textContent = text;
    const search = document.createElement("input"), count = document.createElement("output");
    search.type = "search";
    search.placeholder = t("find");
    search.setAttribute("aria-label", t("find"));
    let matches = [], index = -1;
    const step = delta => {
      if (!matches.length) return;
      matches[index]?.classList.remove("current");
      index = (index + delta + matches.length) % matches.length;
      matches[index].classList.add("current");
      matches[index].scrollIntoView({block:"center"});
      count.textContent = (index + 1) + " / " + matches.length + (matches.length === 500 ? "+" : "");
    };
    search.addEventListener("input", () => {
      const term = search.value;
      matches = []; index = -1; count.textContent = "";
      if (!term) { pre.textContent = text; return; }
      const pattern = new RegExp(term.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "giu");
      let start = 0, match;
      pre.replaceChildren();
      while (matches.length < 500 && (match = pattern.exec(text))) {
        const mark = document.createElement("mark");
        mark.textContent = match[0];
        pre.append(text.slice(start, match.index), mark);
        start = pattern.lastIndex;
        matches.push(mark);
      }
      pre.append(text.slice(start));
      count.textContent = "0";
      step(1);
    });
    search.addEventListener("keydown", event => {
      if (event.key === "Enter") { event.preventDefault(); step(event.shiftKey ? -1 : 1); }
    });
    tools.append(search, count);
    body.append(pre);
    if (/\.[ct]sv$/i.test(record.filename)) {
      const table = document.createElement("table");
      const first = text.split("\n", 1)[0].replace(/"[^"]*"/g, "");
      const delimiter = /\.tsv$/i.test(record.filename) ? "\t" :
        first.split(";").length > first.split(",").length ? ";" : ",";
      let value = "", quoted = false, row = table.insertRow();
      for (let i = 0; i <= text.length; i++) {
        const c = text[i];
        if (c === '"') {
          if (quoted && text[i + 1] === '"') { value += '"'; i++; }
          else quoted = !quoted;
        } else if (i === text.length || (!quoted && (c === delimiter || c === "\n"))) {
          if (row.cells.length < 32) row.insertCell().textContent = value;
          value = "";
          if (c === "\n") {
            if (table.rows.length >= 200 || i === text.length - 1) break;
            row = table.insertRow();
          }
        } else if (c !== "\r") value += c;
      }
      const note = document.createElement("small");
      note.textContent = t("limit");
      const toggle = button(t("source"), () => {
        const grid = body.contains(pre);
        toggle.textContent = t(grid ? "source" : "table");
        body.replaceChildren(grid ? table : pre);
        tools.replaceChildren(...(grid ? [toggle, note] : [toggle, search, count]));
        toggle.focus();
      });
      tools.replaceChildren(toggle, note);
      body.replaceChildren(table);
    }
  } else if (["image", "audio", "video"].includes(kind)) {
    const media = document.createElement(kind === "image" ? "img" : kind);
    media.addEventListener("error", () => {
      if (!body.contains(media)) return;
      body.textContent = t("metadata_only");
      find("file-message").textContent = t("preview_failed");
    }, {once:true});
    media.src = "/api/library/content/" + encodeURIComponent(record.id);
    if (kind === "image") {
      media.alt = record.filename;
      const zoom = button("+", () => {
        const full = media.classList.toggle("original");
        zoom.textContent = full ? "−" : "+";
      });
      media.addEventListener("click", () => zoom.click());
      tools.append(zoom);
    } else { media.controls = true; media.preload = "metadata"; }
    body.append(media);
  } else body.textContent = t("metadata_only");
};
