const $ = (id) => document.getElementById(id);
const money = (value) => new Intl.NumberFormat("en-IN", {
  style: "currency", currency: "INR"
}).format(Number(value || 0));

const today = new Date();
$("monthPicker").value = `${today.getFullYear()}-${String(today.getMonth()+1).padStart(2,"0")}`;
$("transactionDate").value = today.toISOString().slice(0,10);

async function api(url, options = {}) {
  const response = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "Something went wrong.");
  return data;
}

function currentMonth() { return $("monthPicker").value; }

async function refresh() {
  if (!currentMonth()) return;
  const [summary, transactions, budgets] = await Promise.all([
    api(`/api/summary?month=${currentMonth()}`),
    api(`/api/transactions?month=${currentMonth()}`),
    api("/api/budgets")
  ]);
  $("incomeTotal").textContent = money(summary.income);
  $("expenseTotal").textContent = money(summary.expenses);
  $("balanceTotal").textContent = money(summary.balance);
  $("balanceTotal").classList.toggle("negative", Number(summary.balance) < 0);
  renderBudgets(budgets);
  renderSummary(summary);
  renderTransactions(transactions);
}

function renderBudgets(budgets) {
  $("budgetList").innerHTML = budgets.map(b => `
    <form class="budget-edit" data-id="${b.id}">
      <strong>${escapeHtml(b.category)}</strong>
      <label class="budget-input">Limit ₹<input name="limit" type="number" min="0" step="0.01" value="${b.limit}" required></label>
      <label class="budget-input">Alert %<input name="alert_percent" type="number" min="1" max="100" value="${b.alert_percent}" required></label>
      <button class="tiny-button" type="submit">Save</button>
    </form>`).join("");
  document.querySelectorAll(".budget-edit").forEach(form => {
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const values = Object.fromEntries(new FormData(form));
      try {
        await api(`/api/budgets/${form.dataset.id}`, {
          method: "PUT",
          body: JSON.stringify(values)
        });
        await refresh();
      } catch (error) { alert(error.message); }
    });
  });
}

function renderSummary(summary) {
  const alerts = summary.categories.filter(c => c.status !== "ok");
  $("alerts").innerHTML = alerts.length ? alerts.map(c => `
    <div class="alert ${c.status === "over" ? "danger" : ""}">
      <strong>${escapeHtml(c.category)}:</strong>
      ${c.status === "over" ? "Budget exceeded" : "Approaching budget"} —
      ${c.percent}% used (${money(c.spent)} of ${money(c.limit)}).
    </div>`).join("") : `<p class="success-note">You're within your set budget limits. Nice work!</p>`;

  $("budgetSummary").innerHTML = summary.categories.map(c => {
    const width = Math.min(Number(c.percent), 100);
    const label = c.status === "over" ? "Over budget" : c.status === "alert" ? "Near limit" : "On track";
    return `<tr><td>${escapeHtml(c.category)}</td><td>${money(c.spent)}</td>
      <td>${Number(c.limit) ? money(c.limit) : "Not set"}</td>
      <td><div class="progress-track"><div class="progress-fill ${c.status}" style="width:${width}%"></div></div>
      <small>${c.percent}%</small></td><td><span class="badge ${c.status}">${label}</span></td></tr>`;
  }).join("");
}

function renderTransactions(items) {
  $("transactionRows").innerHTML = items.map(t => `
    <tr><td>${t.transaction_date}</td><td><span class="type ${t.kind}">${t.kind}</span></td>
    <td>${escapeHtml(t.category)}</td><td>${escapeHtml(t.description || "—")}</td>
    <td class="${t.kind === "income" ? "income-text" : ""}">${t.kind === "income" ? "+" : "−"}${money(t.amount)}</td>
    <td class="actions"><button class="text-button" data-edit="${t.id}">Edit</button>
    <button class="text-button delete" data-delete="${t.id}">Delete</button></td></tr>`).join("");
  $("emptyState").classList.toggle("hidden", items.length !== 0);
  document.querySelectorAll("[data-edit]").forEach(btn => btn.addEventListener("click", () => editTransaction(items.find(t => t.id == btn.dataset.edit))));
  document.querySelectorAll("[data-delete]").forEach(btn => btn.addEventListener("click", () => deleteTransaction(btn.dataset.delete)));
}

function editTransaction(t) {
  $("transactionId").value = t.id;
  $("kind").value = t.kind;
  $("category").value = t.category;
  // Add a temporary option if the transaction has a category not in the standard list.
  if (![...$("category").options].some(o => o.value === t.category)) {
    $("category").add(new Option(t.category, t.category));
  }
  $("amount").value = t.amount;
  $("transactionDate").value = t.transaction_date;
  $("description").value = t.description;
  $("formTitle").textContent = "Edit transaction";
  $("saveButton").textContent = "Save changes";
  $("cancelEdit").classList.remove("hidden");
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function resetForm() {
  $("transactionForm").reset();
  $("transactionId").value = "";
  $("transactionDate").value = today.toISOString().slice(0,10);
  $("formTitle").textContent = "Add a transaction";
  $("saveButton").textContent = "Add transaction";
  $("cancelEdit").classList.add("hidden");
}

async function deleteTransaction(id) {
  if (!confirm("Delete this transaction?")) return;
  try { await api(`/api/transactions/${id}`, { method: "DELETE" }); await refresh(); }
  catch (error) { alert(error.message); }
}

$("transactionForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const id = $("transactionId").value;
  const payload = {
    kind: $("kind").value,
    category: $("category").value,
    amount: $("amount").value,
    transaction_date: $("transactionDate").value,
    description: $("description").value
  };
  try {
    await api(id ? `/api/transactions/${id}` : "/api/transactions", {
      method: id ? "PUT" : "POST",
      body: JSON.stringify(payload)
    });
    $("formMessage").textContent = id ? "Transaction updated." : "Transaction added.";
    resetForm();
    await refresh();
  } catch (error) { $("formMessage").textContent = error.message; }
});
$("cancelEdit").addEventListener("click", resetForm);
$("monthPicker").addEventListener("change", refresh);
$("exportButton").addEventListener("click", () => {
  window.location.href = `/api/export.csv?month=${currentMonth()}`;
});

// Prevent transaction descriptions/categories from being interpreted as HTML.
function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, ch => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#039;"
  }[ch]));
}

refresh().catch(error => {
  $("alerts").innerHTML = `<div class="alert danger">${escapeHtml(error.message)}</div>`;
});