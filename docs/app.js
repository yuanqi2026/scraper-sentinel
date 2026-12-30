const cases = {
  html: {
    file: "examples/html/drifted.html",
    rows: [
      ["Trail Lamp", "NS-100", "$129.99"],
      ["Camp Kettle", "NS-101", "$49.50"],
      ["Field Notebook", "NS-102", "$18.00"],
      ["Titanium Mug", "NS-103", "$72.00"]
    ],
    field: "price",
    title: "Field disappeared from every record",
    copy: "The configured selector resolved 4/4 records in the baseline and 0/4 now. HTTP status stayed 200.",
    before: "4 / 4",
    after: "0 / 4",
    type: "number",
    confidence: "86%",
    candidate: "div.price-box > span.price-value",
    why: "Same tag, matching depth, numeric value fits baseline range, resolves 4 current records."
  },
  json: {
    file: "examples/json/drifted.json",
    rows: [
      ["A-100", "salePrice", "\"129.99 USD\""],
      ["A-101", "salePrice", "\"49.50 USD\""],
      ["A-102", "salePrice", "\"18.00 USD\""],
      ["A-103", "salePrice", "\"72.00 USD\""]
    ],
    field: "price",
    title: "API field renamed and reformatted",
    copy: "data.items[].price returned 0/5 values. The API returned HTTP 200 and a new numeric-formatted string at salePrice.",
    before: "5 / 5",
    after: "0 / 5",
    type: "number",
    confidence: "95%",
    candidate: "data.items[].salePrice",
    why: "Similar key name, value shape matches baseline, numeric range overlaps baseline. Observed: 129.99 USD."
  }
};

function renderCase(name) {
  const data = cases[name];
  const rows = document.getElementById("drift-rows");
  rows.innerHTML = "";
  const isJson = name === "json";
  data.rows.forEach((row) => {
    const el = document.createElement("div");
    el.className = "drift-row";
    el.innerHTML = isJson
      ? `<div><b>${row[0]}</b><small>new key: ${row[1]}</small></div><span class="broken-value">${row[2]}</span>`
      : `<div><b>${row[0]}</b><small>${row[1]}</small></div><span class="broken-value">field missing</span>`;
    rows.appendChild(el);
  });
  document.getElementById("demo-file").textContent = data.file;
  document.getElementById("incident-field").textContent = data.field;
  document.getElementById("incident-title").textContent = data.title;
  document.getElementById("incident-copy").textContent = data.copy;
  document.getElementById("ev-before").textContent = data.before;
  document.getElementById("ev-after").textContent = data.after;
  document.getElementById("ev-type").textContent = data.type;
  document.getElementById("confidence").textContent = data.confidence;
  document.getElementById("candidate").textContent = data.candidate;
  document.getElementById("why").textContent = data.why;
  document.getElementById("conf-fill").style.width = data.confidence;
}

document.querySelectorAll(".demo-tab").forEach((tab) => {
  tab.addEventListener("click", () => {
    document.querySelectorAll(".demo-tab").forEach((x) => {
      x.classList.remove("active");
      x.setAttribute("aria-selected", "false");
    });
    tab.classList.add("active");
    tab.setAttribute("aria-selected", "true");
    renderCase(tab.dataset.case);
  });
});

renderCase("html");

const copyButton = document.getElementById("copy-install");
copyButton.addEventListener("click", async () => {
  const value = document.getElementById("install-command").textContent;
  try {
    await navigator.clipboard.writeText(value);
    copyButton.textContent = "Copied";
    setTimeout(() => (copyButton.textContent = "Copy"), 1600);
  } catch (_) {
    copyButton.textContent = "Select text";
  }
});

const observer = new IntersectionObserver(
  (entries) => {
    entries.forEach((entry) => entry.isIntersecting && entry.target.classList.add("visible"));
  },
  { threshold: 0.12 }
);
document.querySelectorAll(".reveal").forEach((element) => observer.observe(element));
