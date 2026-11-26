let stopped = false;
let refreshing = false;
let busy = false;
let resultsSource = "scenario";
let activeRun = null;
let lastScenarioStatus = null;
let lastScenarioId = null;

const $ = (id) => document.getElementById(id);
const SVG_NS = "http://www.w3.org/2000/svg";
const COLORS = ["#1f77b4", "#d62728", "#2ca02c", "#9467bd", "#ff7f0e"];

async function api(path, options) {
  const response = await fetch(path, options);
  if (!response.ok) {
    throw new Error(await response.text());
  }
  return response.json();
}

function button(text, onClick, disabled = false) {
  const element = document.createElement("button");
  element.textContent = text;
  element.disabled = disabled;
  element.addEventListener("click", onClick);
  return element;
}

function stateClass(state) {
  if (state === "UP") return "up";
  if (state === "PROBING") return "probing";
  if (state === "DRAINING") return "draining";
  return "down";
}

function showError(error) {
  $("summary").textContent = "Ошибка: " + error.message;
}

function parseBackend(body) {
  try {
    return JSON.parse(body).backend_id ?? "";
  } catch {
    return "";
  }
}

function renderBackends(tbody, backends) {
  tbody.innerHTML = "";

  for (const backend of backends) {
    const row = document.createElement("tr");
    const cells = [
      backend.id,
      backend.base_delay_ms ?? "—",
      backend.last_measured_ms ?? "—",
      backend.estimate_ms ?? "—",
      backend.state,
      backend.active,
      `${backend.healthy === null ? "—" : backend.healthy ? "on" : "off"} (${backend.health_successes}/${backend.health_failures})`,
      backend.last_probe_ms ?? "—",
    ];

    for (const value of cells) {
      const cell = document.createElement("td");
      cell.textContent = value;
      row.appendChild(cell);
    }
    row.children[4].className = stateClass(backend.state);

    const actions = document.createElement("td");

    const delay = document.createElement("input");
    delay.type = "number";
    delay.min = "0";
    delay.size = 5;
    delay.placeholder = "мс";
    delay.value = backend.base_delay_ms ?? "";
    delay.disabled = busy;
    actions.appendChild(delay);

    actions.appendChild(
      button(
        "Применить",
        async () => {
          if (!delay.value) return;
          try {
            await api(`/ui/backend/${backend.id}/delay`, {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ delay_ms: Number(delay.value) }),
            });
            await refresh();
          } catch (error) {
            showError(error);
          }
        },
        busy
      )
    );

    actions.appendChild(
      button(
        backend.healthy === false ? "Включить" : "Выключить",
        async () => {
          const healthy = backend.healthy === false;
          try {
            await api(`/ui/backend/${backend.id}/health`, {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ healthy }),
            });
            await refresh();
          } catch (error) {
            showError(error);
          }
        },
        busy
      )
    );

    actions.appendChild(
      button(
        "Проба",
        async () => {
          try {
            await api(`/ui/backend/${backend.id}/probe`, { method: "POST" });
            await refresh();
          } catch (error) {
            showError(error);
          }
        },
        busy
      )
    );

    row.appendChild(actions);
    tbody.appendChild(row);
  }
}

function svgElement(name, attributes, text) {
  const element = document.createElementNS(SVG_NS, name);
  for (const [key, value] of Object.entries(attributes)) {
    element.setAttribute(key, String(value));
  }
  if (text !== undefined) {
    element.textContent = text;
  }
  return element;
}

function renderChart(containerId, timeline, options = {}) {
  const container = $(containerId);
  container.innerHTML = "";
  const samples = timeline?.[options.key ?? "samples"] ?? [];
  if (!samples.length) {
    container.textContent = options.emptyText ?? "Данных пока нет.";
    return;
  }

  const width = 920;
  const height = 320;
  const left = 56;
  const right = 18;
  const top = 72;
  const bottom = 42;
  const plotWidth = width - left - right;
  const plotHeight = height - top - bottom;

  const ids = timeline.ids ?? [];
  const values = samples.flatMap((sample) =>
    (sample.values ?? []).filter(
      (value) => value !== null && value !== undefined
    )
  );
  const maxValue = values.length ? Math.max(...values) : 0;
  let step = options.step ?? 5;
  if (typeof step === "function") {
    step = step(maxValue);
  }
  const minTop = options.minTop ?? step;
  const yMax = Math.max(minTop, Math.ceil(maxValue / step) * step);
  const ticks = Math.max(1, Math.round(yMax / step));
  const markerTimes = (timeline.markers ?? []).map((marker) => marker.t);
  const xMin = Math.min(samples[0].t, ...markerTimes);
  const xMax = Math.max(samples[samples.length - 1].t, xMin + 0.5);
  const xSpan = xMax - xMin;

  const x = (value) => left + ((value - xMin) / xSpan) * plotWidth;
  const y = (value) => top + plotHeight - (value / yMax) * plotHeight;

  const svg = svgElement("svg", {
    viewBox: `0 0 ${width} ${height}`,
    role: "img",
    "aria-label": options.ariaLabel ?? "График",
  });

  for (let index = 0; index <= ticks; index += 1) {
    const value = (yMax / ticks) * index;
    const yPos = y(value);
    svg.appendChild(
      svgElement("line", {
        x1: left,
        y1: yPos,
        x2: left + plotWidth,
        y2: yPos,
        class: "grid",
      })
    );
    svg.appendChild(
      svgElement(
        "text",
        {
          x: left - 8,
          y: yPos + 4,
          class: "axis-label",
          "text-anchor": "end",
        },
        String(Math.round(value))
      )
    );
  }

  for (let index = 0; index <= 5; index += 1) {
    const value = xMin + (xSpan / 5) * index;
    const xPos = x(value);
    svg.appendChild(
      svgElement("line", {
        x1: xPos,
        y1: top,
        x2: xPos,
        y2: top + plotHeight,
        class: "grid",
      })
    );
    svg.appendChild(
      svgElement(
        "text",
        {
          x: xPos,
          y: top + plotHeight + 18,
          class: "axis-label",
          "text-anchor": "middle",
        },
        value.toFixed(1)
      )
    );
  }

  svg.appendChild(
    svgElement("line", {
      x1: left,
      y1: top + plotHeight,
      x2: left + plotWidth,
      y2: top + plotHeight,
      class: "axis",
    })
  );
  svg.appendChild(
    svgElement("line", {
      x1: left,
      y1: top,
      x2: left,
      y2: top + plotHeight,
      class: "axis",
    })
  );

  svg.appendChild(
    svgElement(
      "text",
      {
        x: left + plotWidth / 2,
        y: height - 8,
        class: "axis-title",
        "text-anchor": "middle",
      },
      "Время от запуска сценария, с"
    )
  );
  svg.appendChild(
    svgElement(
      "text",
      {
        x: 14,
        y: top + plotHeight / 2,
        class: "axis-title",
        "text-anchor": "middle",
        transform: `rotate(-90 14 ${top + plotHeight / 2})`,
      },
      options.yLabel ?? "Значение"
    )
  );

  for (const marker of timeline.markers ?? []) {
    if (marker.t < xMin || marker.t > xMax) continue;
    if (marker.label === "Старт сценария") continue;
    const xPos = x(marker.t);
    svg.appendChild(
      svgElement("line", {
        x1: xPos,
        y1: top,
        x2: xPos,
        y2: top + plotHeight,
        class: "marker",
      })
    );
    const anchor =
      marker.t - xMin < xSpan * 0.12
        ? "start"
        : marker.t > xMax - xSpan * 0.12
          ? "end"
          : "middle";
    svg.appendChild(
      svgElement(
        "text",
        {
          x: xPos,
          y: top - 14,
          class: "marker-label",
          "text-anchor": anchor,
        },
        marker.label
      )
    );
  }

  ids.forEach((backendId, backendIndex) => {
    const color = COLORS[backendIndex % COLORS.length];
    let path = "";
    let previousValue = null;
    samples.forEach((sample) => {
      const value = sample.values?.[backendIndex];
      if (value === null || value === undefined) {
        previousValue = null;
        return;
      }
      const xPos = x(sample.t).toFixed(1);
      const yPos = y(value).toFixed(1);
      if (previousValue === null) {
        path += `M ${xPos} ${yPos}`;
      } else if (value === previousValue) {
        path += ` L ${xPos} ${yPos}`;
      } else {
        path += ` L ${xPos} ${y(previousValue).toFixed(1)} L ${xPos} ${yPos}`;
      }
      previousValue = value;
    });
    if (path) {
      svg.appendChild(
        svgElement("path", { d: path, stroke: color, class: "series" })
      );
    }
  });

  const legend = svgElement("g", {});
  ids.forEach((backendId, index) => {
    const xPos = left + index * 110;
    legend.appendChild(
      svgElement("line", {
        x1: xPos,
        y1: 14,
        x2: xPos + 26,
        y2: 14,
        stroke: COLORS[index % COLORS.length],
        class: "legend-line",
      })
    );
    legend.appendChild(
      svgElement(
        "text",
        { x: xPos + 32, y: 18, class: "legend-label" },
        `Сервер ${backendId}`
      )
    );
  });
  svg.appendChild(legend);

  container.appendChild(svg);
}

function countsText(counts) {
  const entries = Object.entries(counts ?? {});
  if (!entries.length) return "—";
  return entries.map(([key, value]) => `${key}: ${value}`).join(", ");
}

function scenarioSummary(scenario) {
  const result = scenario.result;
  if (!result) return "";
  const lines = [];
  if (result.phases) {
    for (const phase of result.phases) {
      lines.push(
        `α = ${String(phase.alpha).replace(".", ",")}: ` +
          `${countsText(phase.backend_counts)}; ` +
          `среднее ${phase.mean_ms} мс, медиана ${phase.median_ms} мс`
      );
    }
  } else if (result.requests) {
    for (const item of result.requests) {
      lines.push(
        `${item.label}: ${item.status}, ${item.backend || "—"}, ${item.ms} мс`
      );
    }
  } else {
    lines.push(
      `Всего: ${result.total}; коды: ${countsText(result.status_counts)}`
    );
    lines.push(`Серверы: ${countsText(result.backend_counts)}`);
    lines.push(
      `Среднее: ${result.mean_ms ?? "—"} мс; ` +
        `медиана: ${result.median_ms ?? "—"} мс`
    );
  }
  if (result.note) {
    lines.push(result.note);
  }
  return lines.join("\n");
}

function renderResults(data) {
  const scenario = data.scenarios;
  const result = $("results");
  if (resultsSource !== "scenario") return;

  if (scenario.status === "running") {
    result.textContent =
      `Сценарий «${scenarioName(scenario)}»\n` +
      `Шаг: ${scenario.step}\n` +
      `Прошло: ${scenario.elapsed ?? 0} с`;
  } else if (scenario.status === "done") {
    result.textContent =
      `Сценарий «${scenarioName(scenario)}» завершён за ` +
      `${scenario.elapsed ?? 0} с\n\n` +
      scenarioSummary(scenario);
  } else if (scenario.status === "error") {
    result.textContent =
      `Сценарий «${scenarioName(scenario)}» завершился с ошибкой:\n` +
      `${scenario.error}`;
  }
}

function scenarioName(scenario) {
  return (
    scenario.items.find((item) => item.id === scenario.id)?.name ?? ""
  );
}

function resultTable(headers, rows) {
  const table = document.createElement("table");
  table.className = "result-table";
  const head = document.createElement("tr");
  for (const header of headers) {
    const cell = document.createElement("th");
    cell.textContent = header;
    head.appendChild(cell);
  }
  table.appendChild(head);
  for (const row of rows) {
    const tr = document.createElement("tr");
    for (const value of row) {
      const cell = document.createElement("td");
      cell.textContent = value ?? "—";
      tr.appendChild(cell);
    }
    table.appendChild(tr);
  }
  return table;
}

function backendColumns(summary) {
  return ["A", "B", "C"].map(
    (id) => summary.backend_counts?.[id] ?? 0
  );
}

function renderScenarioResult(scenarios) {
  const container = $("scenario-result");
  container.innerHTML = "";
  const result = scenarios.result;
  if (!result) return;

  const title = document.createElement("h3");
  title.textContent = "Результат";
  container.appendChild(title);

  if (result.phases) {
    const rows = result.phases.map((phase) => [
      phase.alpha,
      ...backendColumns(phase),
      phase.mean_ms ?? "—",
      phase.median_ms ?? "—",
    ]);
    container.appendChild(
      resultTable(
        ["α", "A", "B", "C", "Среднее, мс", "Медиана, мс"],
        rows
      )
    );
  } else if (result.requests) {
    const rows = result.requests.map((item) => [
      item.label,
      item.status,
      item.backend || "—",
      item.ms,
    ]);
    container.appendChild(
      resultTable(["Запрос", "Код", "Сервер", "мс"], rows)
    );
  } else {
    container.appendChild(
      resultTable(
        ["Всего", "Коды", "Серверы", "Среднее", "Медиана"],
        [
          [
            result.total,
            countsText(result.status_counts),
            countsText(result.backend_counts),
            result.mean_ms ?? "—",
            result.median_ms ?? "—",
          ],
        ]
      )
    );
  }

  if (result.note) {
    const note = document.createElement("p");
    note.className = "hint";
    note.textContent = result.note;
    container.appendChild(note);
  }
}

function renderScenarios(scenarios) {
  const status = $("scenario-status");
  status.className = "scenario-status";
  const name =
    scenarios.items.find((item) => item.id === scenarios.id)?.name ?? "";

  if (scenarios.status === "running") {
    status.classList.add("running");
    status.textContent = `Выполняется: ${name} — ${scenarios.step} (${scenarios.elapsed ?? 0} с)`;
  } else if (scenarios.status === "error") {
    status.classList.add("error");
    status.textContent = `Ошибка сценария «${name}»: ${scenarios.error}`;
  } else if (scenarios.status === "done") {
    status.classList.add("done");
    status.textContent = `Готово: ${name} (${scenarios.elapsed ?? 0} с)`;
  } else {
    status.textContent = "Сценарий не запущен.";
  }

  const list = $("scenarios");
  list.innerHTML = "";
  for (const item of scenarios.items) {
    const card = document.createElement("div");
    card.className = "scenario-card";
    if (item.id === scenarios.id && scenarios.status === "running") {
      card.classList.add("active");
    }

    const heading = document.createElement("h3");
    heading.textContent = item.name;
    card.appendChild(heading);

    const description = document.createElement("p");
    description.textContent = item.description;
    card.appendChild(description);

    const meta = document.createElement("p");
    meta.className = "scenario-meta";
    meta.textContent = `Длительность: ${item.duration}`;
    card.appendChild(meta);

    card.appendChild(
      button(
        scenarios.status === "running" ? "Выполняется…" : "Запустить",
        async () => {
          try {
            await api(`/ui/scenario/${item.id}`, { method: "POST" });
            await refresh();
          } catch (error) {
            showError(error);
          }
        },
        scenarios.status === "running"
      )
    );

    list.appendChild(card);
  }

  renderScenarioResult(scenarios);
}

function render(data) {
  const scenario = data.scenarios;
  busy = scenario?.status === "running";
  if (
    scenario?.status === "running" &&
    (lastScenarioStatus !== "running" || lastScenarioId !== scenario.id)
  ) {
    resultsSource = "scenario";
    $("results").textContent = "";
  }
  lastScenarioStatus = scenario?.status ?? null;
  lastScenarioId = scenario?.id ?? null;

  $("summary").textContent =
    `seq=${data.seq}, alpha=${data.alpha}, probe_every=${data.probe_every}`;

  const alpha = $("alpha");
  if (document.activeElement !== alpha) {
    alpha.value = data.alpha;
  }
  alpha.disabled = busy;
  $("apply-alpha").disabled = busy;
  $("probe-all").disabled = busy;
  $("send").disabled = busy;
  $("clear-view").disabled = false;
  $("req-count").disabled = busy;
  $("req-concurrency").disabled = busy;
  $("req-pause").disabled = busy;
  $("req-pause-after").disabled = busy;

  const tbody = $("servers");
  const focused = document.activeElement;
  const editing =
    focused &&
    focused.tagName === "INPUT" &&
    tbody.contains(focused);
  if (!editing || busy) {
    renderBackends(tbody, data.backends);
  }

  renderChart("chart-estimates", data.timeline, {
    key: "estimates",
    yLabel: "Оценка задержки, мс",
    step: (max) => (max > 300 ? 100 : 50),
    minTop: 100,
    emptyText: "Оценок пока нет.",
    ariaLabel: "График сглаженных оценок задержки",
  });
  renderChart("chart", data.timeline, {
    key: "samples",
    yLabel: "Активные соединения",
    step: 5,
    minTop: 5,
    emptyText: "Данных пока нет.",
    ariaLabel: "График активных соединений",
  });
  renderScenarios(scenario);
  renderResults(data);

  $("logs").textContent = data.logs.length
    ? data.logs.map((event) => JSON.stringify(event)).join("\n")
    : "Журнал пуст.";
}

async function refresh() {
  if (stopped || refreshing) return;
  refreshing = true;
  try {
    render(await api("/ui/state"));
  } catch (error) {
    $("summary").textContent =
      "Нет связи с балансировщиком: " + error.message;
  } finally {
    refreshing = false;
  }
}

function sleepWithAbort(ms, signal) {
  return new Promise((resolve, reject) => {
    if (signal.aborted) {
      reject(new DOMException("Aborted", "AbortError"));
      return;
    }
    const timer = setTimeout(resolve, ms);
    signal.addEventListener(
      "abort",
      () => {
        clearTimeout(timer);
        reject(new DOMException("Aborted", "AbortError"));
      },
      { once: true }
    );
  });
}

async function sendRequests() {
  if (activeRun) {
    activeRun.controller.abort();
  }
  const controller = new AbortController();
  const promise = runRequests(controller);
  activeRun = { controller, promise };
  try {
    await promise;
  } finally {
    if (activeRun?.controller === controller) {
      activeRun = null;
    }
  }
}

async function runRequests(controller) {
  resultsSource = "manual";
  $("results").textContent = "Выполняются ручные запросы…";
  const count = Math.max(1, Number($("req-count").value) || 1);
  const concurrency = Math.max(
    1,
    Math.min(count, Number($("req-concurrency").value) || 1)
  );
  const pause = Math.max(0, Number($("req-pause").value) || 0);
  const pauseAfter = Math.max(
    0,
    Number($("req-pause-after").value) || 0
  );
  const queue = Array.from({ length: count }, (_, index) => index + 1);
  let sentCount = 0;

  async function pace() {
    if (pause > 0) {
      await sleepWithAbort(pause, controller.signal);
    }
    if (pauseAfter > 0 && sentCount > 0 && sentCount % 5 === 0) {
      await sleepWithAbort(pauseAfter, controller.signal);
    }
    sentCount += 1;
  }
  const results = [];
  const baseId = Date.now();

  async function worker() {
    while (queue.length) {
      if (controller.signal.aborted) break;
      const number = queue.shift();
      if (number === undefined) break;
      try {
        await pace();
      } catch (error) {
        if (controller.signal.aborted) break;
        throw error;
      }
      const requestId = `ui-${baseId}-${number}`;
      const params = new URLSearchParams({ request_id: requestId });

      const started = performance.now();
      try {
        const response = await fetch(`/work?${params}`, {
          signal: controller.signal,
        });
        const body = await response.text();
        results.push({
          requestId,
          http: response.status,
          backend: parseBackend(body),
          ms: Math.round(performance.now() - started),
        });
      } catch (error) {
        if (controller.signal.aborted) break;
        results.push({
          requestId,
          http: 0,
          backend: "",
          ms: Math.round(performance.now() - started),
          error: String(error),
        });
      }
    }
  }

  await Promise.all(
    Array.from({ length: concurrency }, () => worker())
  );

  if (controller.signal.aborted) {
    $("results").textContent = "Запросы остановлены.";
    return;
  }

  results.sort((a, b) => a.requestId.localeCompare(b.requestId));
  $("results").textContent =
    "Ручные запросы:\n" +
    results
      .map(
        (item) =>
          `${item.requestId} status=${item.http} backend=${item.backend} ` +
          `${item.ms}ms${item.error ? " " + item.error : ""}`
      )
      .join("\n");
  await refresh();
}

document.addEventListener("DOMContentLoaded", () => {
  $("apply-alpha").addEventListener("click", async () => {
    try {
      await api("/ui/alpha", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ alpha: Number($("alpha").value) }),
      });
      await refresh();
    } catch (error) {
      showError(error);
    }
  });

  $("probe-all").addEventListener("click", async () => {
    try {
      await api("/ui/probe-all", { method: "POST" });
      await refresh();
    } catch (error) {
      showError(error);
    }
  });

  $("send").addEventListener("click", sendRequests);

  $("clear-view").addEventListener("click", async () => {
    if (!confirm("Остановить текущие запросы и очистить журнал?")) return;
    try {
      const run = activeRun;
      if (run) {
        run.controller.abort();
        await run.promise.catch(() => {});
      }
      await api("/ui/reset-view", { method: "POST" });
      resultsSource = "none";
      lastScenarioStatus = null;
      lastScenarioId = null;
      $("results").textContent = "";
      await refresh();
    } catch (error) {
      showError(error);
    }
  });

  $("stop").addEventListener("click", async () => {
    if (!confirm("Остановить балансировщик?")) return;
    try {
      await fetch("/_control/shutdown", { method: "POST" });
    } catch {
      // Сервер уже мог остановиться.
    }
    stopped = true;
    $("summary").textContent = "Балансировщик остановлен";
  });

  refresh();
  setInterval(refresh, 500);
});
