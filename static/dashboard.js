// Live cost estimate: asks the budget model again whenever an input changes.
const form = document.getElementById("whatif");
const cost = document.getElementById("cost");
const range = document.getElementById("range");
const inr = (n) => "₹" + n.toLocaleString("en-IN");
let latest = 0;
let timer;

async function update() {
  const call = ++latest;
  try {
    const res = await fetch(`${form.dataset.url}?${new URLSearchParams(new FormData(form))}`);
    const data = await res.json();
    if (call !== latest) return; // a newer request is on its way
    cost.textContent = res.ok ? inr(data.total) : "";
    range.textContent = res.ok
      ? `Likely ${inr(data.low)} to ${inr(data.high)}, before entry fees.`
      : data.error;
  } catch {
    if (call === latest) range.textContent = "Could not reach the server. Check your connection and move a slider to retry.";
  }
}

form.addEventListener("input", (e) => {
  if (e.target.type === "range") e.target.closest("label").querySelector("output").value = e.target.value;
  clearTimeout(timer);
  timer = setTimeout(update, 150);
});
form.addEventListener("submit", (e) => e.preventDefault());
update();
