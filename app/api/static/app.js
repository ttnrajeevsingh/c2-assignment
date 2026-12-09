// Demo page. All text from the server is added with textContent (never innerHTML),
// so document text can never run as HTML or JavaScript in the page.

const keySelect = document.getElementById("key");
const questionBox = document.getElementById("question");
const statusLine = document.getElementById("status");
const output = document.getElementById("output");

function headersFor(apiKey) {
  const headers = { "Content-Type": "application/json" };
  if (apiKey) {
    headers["X-API-Key"] = apiKey;
  }
  return headers;
}

function showStatus(text, isOk) {
  statusLine.textContent = text;
  statusLine.className = isOk ? "status ok" : "status error";
}

function addElement(parent, tag, text, className) {
  const element = document.createElement(tag);
  if (text !== undefined) {
    element.textContent = text;
  }
  if (className) {
    element.className = className;
  }
  parent.appendChild(element);
  return element;
}

async function askQuestion() {
  const apiKey = keySelect.value;
  output.replaceChildren();
  showStatus("Thinking...", true);

  const response = await fetch("/ask", {
    method: "POST",
    headers: headersFor(apiKey),
    body: JSON.stringify({ question: questionBox.value }),
  });
  const data = await response.json();

  if (response.status !== 200) {
    showStatus("HTTP " + response.status + ": " + (data.error || "error"), false);
    return;
  }
  showStatus("HTTP 200", true);
  addElement(output, "p", data.answer, "answer");

  if (data.citations.length > 0) {
    addElement(output, "h3", "Citations");
    const list = addElement(output, "ul");
    for (const citation of data.citations) {
      addElement(list, "li", citation.title + " / " + citation.section);
    }
  }
  addElement(output, "p", "Agent steps: " + data.steps.join(" -> "), "muted");
}

async function listSources() {
  const apiKey = keySelect.value;
  output.replaceChildren();

  // A direct call to the MCP server (JSON-RPC "tools/call"), not through the agent
  const headers = headersFor(apiKey);
  headers["Accept"] = "application/json, text/event-stream";
  const response = await fetch("/mcp", {
    method: "POST",
    headers: headers,
    body: JSON.stringify({
      jsonrpc: "2.0", id: 1, method: "tools/call",
      params: { name: "list_sources", arguments: {} },
    }),
  });

  if (response.status !== 200) {
    showStatus("MCP HTTP " + response.status + ": unauthorized", false);
    return;
  }
  const data = await response.json();
  const result = JSON.parse(data.result.content[0].text);
  showStatus("MCP HTTP 200: " + result.sources.length + " documents", true);

  const table = addElement(output, "table");
  const header = addElement(table, "tr");
  for (const name of ["Title", "Team", "Version", "doc_id"]) {
    addElement(header, "th", name);
  }
  for (const source of result.sources) {
    const row = addElement(table, "tr");
    addElement(row, "td", source.title);
    addElement(row, "td", source.team);
    addElement(row, "td", source.version);
    addElement(row, "td", source.doc_id);
  }
}

async function showAudit() {
  output.replaceChildren();
  const response = await fetch("/audit", { headers: headersFor("admin_key") });
  if (response.status !== 200) {
    showStatus("HTTP " + response.status, false);
    return;
  }
  const data = await response.json();
  showStatus("Latest audit entries (no raw keys are stored)", true);

  const table = addElement(output, "table");
  const header = addElement(table, "tr");
  for (const name of ["Time", "Team", "Tool", "Query", "Outcome"]) {
    addElement(header, "th", name);
  }
  for (const entry of data.entries) {
    const row = addElement(table, "tr");
    addElement(row, "td", entry.time);
    addElement(row, "td", entry.team);
    addElement(row, "td", entry.tool);
    addElement(row, "td", entry.query);
    addElement(row, "td", entry.outcome);
  }
}

// Clicking a sample question puts it in the question box
for (const button of document.querySelectorAll("#samples button")) {
  button.addEventListener("click", function () {
    questionBox.value = button.textContent;
    questionBox.focus();
  });
}

document.getElementById("ask").addEventListener("click", askQuestion);
document.getElementById("sources").addEventListener("click", listSources);
document.getElementById("audit").addEventListener("click", showAudit);
