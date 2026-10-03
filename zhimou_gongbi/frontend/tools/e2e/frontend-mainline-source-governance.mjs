// Real React app, all API requests intercepted; synthetic receivers only.
import fs from "node:fs";
import path from "node:path";
import assert from "node:assert/strict";
import { chromium } from "playwright";
const base = process.env.ZHIMOU_UI_TEST_BASE || "http://127.0.0.1:3948";
const origin = new URL(base);
if (!["127.0.0.1", "localhost"].includes(origin.hostname) || origin.port !== "3948") throw new Error("Only isolated port 3948 is permitted");
const out = path.resolve("output/playwright/mainline/source-governance-tests");
fs.mkdirSync(out, { recursive: true });
const selection = process.env.ZHIMOU_UI_TEST_CASES ? new Set(process.env.ZHIMOU_UI_TEST_CASES.split(",")) : null;
const results = { mode: "real-app-synthetic-all-api", port: 3948, started_at: (new Date()).toISOString(), cases: [] };
const browser = await chromium.launch(), sessions = new Set();
const a = { id: "syn-a", code: "A", name: "隔离项目 A", is_active: true, status: "active" }, b = { ...a, id: "syn-b", code: "B", name: "隔离项目 B" };
const mapping = (revision = 1, project = "syn-a", extra = {}) => ({ id: `${project}-rev-${revision}`, project_id: project, source_system: "BOQ", external_id: "BOQ-001", source_version: "合同R1", target_type: "work_task", target_id: `${project}-task`, is_active: true, note: "原始合成人工说明", governance_revision: revision, supersedes_id: revision > 1 ? `${project}-rev-${revision - 1}` : null, confirmed_by: "syn-user", confirmed_at: "2026-10-01T10:00:00", created_by: "syn-user", created_at: "2026-10-01T10:00:00", confirmation_status: "confirmed", ...extra });
const config = (project = "syn-a") => ({ project_id: project, scope: "project_dictionary_only", categories: { crew: { values: project === "syn-a" ? ["合成甲队", "合成乙队"] : ["项目B独立队伍"], revision: 1, updated_at: null }, unit: { values: ["m³", "立方米"], revision: 1, updated_at: null }, process: { values: ["合成开挖"], revision: 1, updated_at: null } } });
const gate = () => {
  let release;
  const promise = new Promise((resolve) => release = resolve);
  return { promise, release };
};
async function arrived(g) {
  let timeout;
  try {
    await Promise.race([g.promise, new Promise((_, reject) => timeout = setTimeout(() => reject(new Error("Synthetic request absent")), 12e3))]);
  } finally {
    clearTimeout(timeout);
  }
}
async function session(options = {}) {
  const context = await browser.newContext({ viewport: { width: options.phone ? 390 : 1440, height: options.phone ? 844 : 1050 }, timezoneId: "Africa/Lagos" });
  const user = { id: "syn-user", username: "synthetic-governance", full_name: "合成治理验收", role: options.role || "admin", project_id: "syn-a" };
  await context.addInitScript(({ user: user2 }) => {
    localStorage.setItem("token", "synthetic-ui-token");
    localStorage.setItem("user", JSON.stringify(user2));
    localStorage.setItem("currentProjectId", "syn-a");
  }, { user });
  const state = { rows: { "syn-a": [mapping()], "syn-b": [mapping(1, "syn-b", { external_id: "PROJECT-B-SOURCE" })] }, configs: { "syn-a": config(), "syn-b": config("syn-b") }, requests: [], writes: [], unexpected: [], errors: [], external: [], holds: [] };
  if (options.empty) state.rows["syn-a"] = [];
  if (options.emptyDictionary) state.configs["syn-a"].categories.crew = { values: [], revision: 0, updated_at: null };
  await context.route("**/*", async (route) => {
    const req = route.request(), url = new URL(req.url()), p = url.pathname.replace("/api/v1", ""), method = req.method(), payload = ["GET", "HEAD", "OPTIONS"].includes(method) ? void 0 : req.postDataJSON();
    if (url.origin !== origin.origin) {
      state.external.push(url.origin);
      return route.abort();
    }
    if (!url.pathname.startsWith("/api/")) return route.continue();
    state.requests.push({ path: p, method, params: Object.fromEntries(url.searchParams), payload });
    if (payload && p !== "/auth/login") state.writes.push({ path: p, method, payload });
    const json = (data) => route.fulfill({ contentType: "application/json", body: JSON.stringify({ code: 200, data, message: "合成隔离接收器" }) });
    const fail = (message, status = 500, data) => route.fulfill({ status, contentType: "application/json", body: JSON.stringify({ code: status, message, data }) });
    if (p === "/auth/login" && method === "POST") return json({ access_token: "synthetic-rotated-token", user: { ...user, id: payload.username === "same-account" ? user.id : "syn-user-b", username: payload.username, full_name: "同项目新身份" } });
    if (options.handler && await options.handler({ route, req, url, p, method, payload, state, json, fail })) return;
    if (p === "/projects" && method === "GET") return json([a, b]);
    if (p === "/workpoints" || p === "/workpoints/tree") return json([]);
    if (p === "/provenance/sources" && method === "GET") {
      const pid = url.searchParams.get("project_id");
      return json({ project_id: pid, scope: "source_identity_only", items: state.rows[pid], notes: [] });
    }
    if (p === "/provenance/sources/targets" && method === "GET") {
      const pid = url.searchParams.get("project_id"), type = url.searchParams.get("target_type");
      return json({ project_id: pid, target_type: type, items: [{ id: `${pid}-${type === "work_task" ? "task" : type === "workpoint" ? "wp" : "p6"}`, name: type === "work_task" ? "合成开挖计量任务" : type === "workpoint" ? "合成基坑分项" : "合成P6作业", code: type === "work_task" ? "T-001" : type === "workpoint" ? "WP-001" : "P6-A1", unit: type === "work_task" ? "m³" : null, metric_code: type === "work_task" ? "quantity" : null, workpoint_id: type === "work_task" ? `${pid}-wp` : null, import_id: type === "p6_task" ? `${pid}-import` : null }], truncated: false });
    }
    if (p === "/provenance/sources" && method === "POST") {
      const pid = url.searchParams.get("project_id"), old = state.rows[pid].filter((r) => [r.source_system, r.external_id, r.source_version].join("|") === [payload.source_system, payload.external_id, payload.source_version].join("|")).sort((a2, b2) => b2.governance_revision - a2.governance_revision)[0];
      if (payload.expected_revision !== (old?.governance_revision || 0) || payload.expected_mapping_id !== (old?.id || null)) return fail("合成版本冲突", 409, { current: old });
      if (old) old.is_active = false;
      const row = mapping(payload.expected_revision + 1, pid, { ...payload, id: `${pid}-saved-${state.writes.length}`, confirmed: true, confirmation_status: "confirmed", supersedes_id: old?.id || null });
      state.rows[pid].push(row);
      return json({ scope: "source_identity_only", mapping: row, notes: [] });
    }
    const read = p.match(/^\/projects\/(syn-[ab])\/dictionaries\/config-view$/);
    if (read && method === "GET") return json(state.configs[read[1]]);
    const write = p.match(/^\/projects\/(syn-[ab])\/dictionaries\/(crew|unit|process)$/);
    if (write && method === "PUT") {
      const current = state.configs[write[1]].categories[write[2]];
      if (payload.expected_revision !== current.revision) return fail("合成词表版本冲突", 409, { revision: current.revision });
      current.values = [...payload.values];
      current.revision += 1;
      return json({ category: write[2], ...current });
    }
    if (payload) {
      state.unexpected.push({ path: p, method, payload });
      return route.abort();
    }
    return json({ items: [], total: 0 });
  });
  const page = await context.newPage();
  page.setDefaultTimeout(12e3);
  page.on("pageerror", (error) => state.errors.push(error.message));
  const s = { context, page, state, options };
  sessions.add(s);
  return s;
}
const dialog = (s) => s.page.getByRole("dialog").last();
async function openSources(s) {
  await s.page.goto(`${base}/settings/project?tab=sources`);
  await s.page.getByRole("heading", { name: "来源关联", exact: true }).waitFor();
  if (!s.options.empty) await s.page.getByRole("list", { name: "来源关联列表" }).waitFor();
}
async function openDictionary(s) {
  await s.page.goto(`${base}/settings/project?tab=dictionaries`);
  await s.page.getByRole("tab", { name: "分包队伍", exact: true }).waitFor();
  await s.page.getByRole("button", { name: "新增词条", exact: true }).waitFor();
}
async function newSource(s) {
  await s.page.getByRole("button", { name: "登记来源关联", exact: true }).click();
  await dialog(s).getByLabel("来源系统", { exact: true }).fill("P6");
  await dialog(s).getByLabel("外部编号", { exact: true }).fill("P6-A1");
  await dialog(s).getByLabel("出处版本", { exact: true }).fill("PLAN-R2");
  await dialog(s).getByLabel("关联对象类型", { exact: true }).click();
  await s.page.getByRole("option", { name: "P6 作业", exact: true }).click();
  await chooseTarget(s, "合成P6作业");
  await dialog(s).getByLabel("人工核对说明与依据", { exact: true }).fill("合成出处PLAN-R2 / P6-A1，人工核对；不作为实绩分配。");
}
async function chooseTarget(s, name) {
  await dialog(s).getByLabel("当前项目内部对象", { exact: true }).click();
  await s.page.getByRole("option", { name: new RegExp(name) }).click();
}
async function confirmSource(s) {
  await dialog(s).getByRole("checkbox", { name: /我已核对来源编号/ }).check();
  await dialog(s).getByRole("button", { name: "确认并保存关联", exact: true }).click();
}
async function chooseProject(s, name) {
  await s.page.getByRole("combobox").first().click();
  await s.page.getByRole("option", { name, exact: true }).click();
}
async function overflow(s) {
  const d = await s.page.evaluate(() => ({ width: innerWidth, scroll: document.documentElement.scrollWidth }));
  assert.ok(d.scroll <= d.width + 1, JSON.stringify(d));
  for (const modal of await s.page.getByRole("dialog").all()) {
    const v = await modal.evaluate((el) => ({ width: el.clientWidth, scroll: el.scrollWidth }));
    assert.ok(v.scroll <= v.width + 1, JSON.stringify(v));
  }
}
async function rotateAccount(s, sameUser = true) {
  await s.page.evaluate(async (same) => {
    if (localStorage.getItem("token") !== "synthetic-ui-token") throw new Error("Synthetic identity required");
    const root = document.getElementById("root");
    const key = Object.keys(root).find((key2) => key2.startsWith("__reactContainer$"));
    const host = root[key], stack = [host.stateNode.current];
    while (stack.length) {
      const fiber = stack.pop(), value = fiber.memoizedProps?.value;
      if (value?.login && value?.logout && value?.user?.id === "syn-user" && value?.token === "synthetic-ui-token") {
        await value.login(same ? "same-account" : "different-account", "synthetic-fixed-password");
        return;
      }
      if (fiber.sibling) stack.push(fiber.sibling);
      if (fiber.child) stack.push(fiber.child);
    }
    throw new Error("Real AuthProvider not found");
  }, sameUser);
  await s.page.getByText("同项目新身份", { exact: true }).waitFor();
}
async function settleResponse(s, response) {
  await response.finished();
  await s.page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))));
}
async function check(id, fn) {
  if (selection && !selection.has(id)) return;
  const prior = new Set(sessions);
  try {
    await fn();
    for (const s of sessions) if (!prior.has(s)) {
      assert.deepEqual(s.state.errors, []);
      assert.deepEqual(s.state.unexpected, []);
      assert.equal(s.state.requests.filter((r) => r.path.endsWith("/merge")).length, 0);
      await s.page.screenshot({ path: path.join(out, id + ".png"), animations: "disabled" });
    }
    results.cases.push({ id, passed: true });
    console.log("[PASS] " + id);
  } catch (error) {
    results.cases.push({ id, passed: false, error: error.stack });
    console.log("[FAIL] " + id + ": " + error.message);
    for (const s of sessions) if (!prior.has(s)) {
      await s.page.screenshot({ path: path.join(out, id + "-failure.png") }).catch(() => {
      });
      fs.writeFileSync(path.join(out, id + "-failure-dom.txt"), await s.page.locator("body").innerText().catch(() => ""));
    }
  } finally {
    for (const s of [...sessions]) if (!prior.has(s)) {
      s.state.holds.forEach((release) => release());
      await s.context.close();
      sessions.delete(s);
    }
  }
}
try {
  await check("manual-source-candidate-no-write-before-confirm", async () => {
    const s = await session({ empty: true, role: "manager" });
    await openSources(s);
    await newSource(s);
    assert.equal(s.state.writes.length, 0);
    assert.equal(await dialog(s).getByRole("button", { name: "确认并保存关联", exact: true }).isEnabled(), false);
    await confirmSource(s);
    await s.page.getByRole("list", { name: "来源关联列表" }).getByText("P6 · P6-A1", { exact: true }).waitFor();
    assert.equal(s.state.writes.length, 1);
    const r = s.state.requests.find((r2) => r2.method === "POST");
    assert.equal(r.params.project_id, "syn-a");
    assert.deepEqual(r.payload, { source_system: "P6", external_id: "P6-A1", source_version: "PLAN-R2", target_type: "p6_task", target_id: "syn-a-p6", note: "合成出处PLAN-R2 / P6-A1，人工核对；不作为实绩分配。", confirmed: true, expected_revision: 0, expected_mapping_id: null });
    await s.page.getByText(/P6 来源关联不等同于计量任务分配/).waitFor();
  });
  await check("append-revision-retains-history-and-frozen-identity", async () => {
    const s = await session();
    await openSources(s);
    await s.page.getByRole("button", { name: "追加修订", exact: true }).click();
    for (const name of ["来源系统", "外部编号", "出处版本"]) assert.equal(await dialog(s).getByLabel(name, { exact: true }).isEnabled(), false);
    await dialog(s).getByLabel("关联对象类型", { exact: true }).click();
    await s.page.getByRole("option", { name: "工程分项", exact: true }).click();
    await chooseTarget(s, "合成基坑分项");
    await dialog(s).getByLabel("人工核对说明与依据", { exact: true }).fill("新合成核对说明");
    await confirmSource(s);
    await s.page.getByText("治理修订 2", { exact: true }).waitFor();
    await s.page.getByRole("checkbox", { name: "显示历史修订", exact: true }).check();
    const list = s.page.getByRole("list", { name: "来源关联列表" });
    assert.equal(await list.locator("li").count(), 2);
    await list.getByText("历史修订", { exact: true }).waitFor();
    assert.equal(s.state.writes[0].payload.expected_revision, 1);
    assert.equal(s.state.writes[0].payload.expected_mapping_id, "syn-a-rev-1");
    assert.equal(s.state.rows["syn-a"][0].note, "原始合成人工说明");
    assert.equal(s.state.rows["syn-a"][0].target_id, "syn-a-task");
  });
  await check("source-conflict-refresh-retains-input-and-explicit-reconfirm", async () => {
    let first = true;
    const s = await session({ handler: async ({ p, method, state, fail }) => {
      if (p !== "/provenance/sources" || method !== "POST" || !first) return false;
      first = false;
      state.rows["syn-a"] = [mapping(2, "syn-a", { target_type: "workpoint", target_id: "syn-a-wp", note: "他人的新说明" })];
      await fail("合成来源被其他人修订", 409);
      return true;
    } });
    await openSources(s);
    await s.page.getByRole("button", { name: "追加修订", exact: true }).click();
    await dialog(s).getByLabel("人工核对说明与依据", { exact: true }).fill("我的草稿保留");
    await confirmSource(s);
    await dialog(s).getByText("合成来源被其他人修订", { exact: true }).waitFor();
    assert.equal(await dialog(s).getByLabel("人工核对说明与依据", { exact: true }).inputValue(), "我的草稿保留");
    assert.equal(await dialog(s).getByRole("button", { name: "确认并保存关联", exact: true }).isEnabled(), false);
    await dialog(s).getByRole("button", { name: "刷新关联并保留输入", exact: true }).click();
    await dialog(s).getByText(/最新治理修订为 2/).waitFor();
    assert.equal(await dialog(s).getByLabel("人工核对说明与依据", { exact: true }).inputValue(), "我的草稿保留");
    assert.equal(await dialog(s).getByRole("checkbox", { name: /我已核对来源编号/ }).isChecked(), false);
    assert.equal(s.state.writes.length, 1);
    await confirmSource(s);
    await s.page.getByText("治理修订 3", { exact: true }).waitFor();
    assert.equal(s.state.writes[1].payload.expected_revision, 2);
    assert.equal(s.state.writes[1].payload.expected_mapping_id, "syn-a-rev-2");
    assert.equal(s.state.writes[1].payload.target_id, "syn-a-task");
  });
  await check("source-busy-lock-and-failure-preserves-draft", async () => {
    const hold = gate(), start = gate();
    const s = await session({ empty: true, handler: async ({ p, method, fail }) => {
      if (p !== "/provenance/sources" || method !== "POST") return false;
      start.release();
      await hold.promise;
      await fail("合成保存失败");
      return true;
    } });
    s.state.holds.push(hold.release);
    await openSources(s);
    await newSource(s);
    await confirmSource(s);
    await arrived(start);
    assert.equal(await dialog(s).getByRole("button", { name: "取消", exact: true }).isEnabled(), false);
    assert.equal(await dialog(s).getByLabel("人工核对说明与依据", { exact: true }).isEnabled(), false);
    await s.page.keyboard.press("Escape");
    assert.equal(await s.page.getByRole("dialog").count(), 1);
    hold.release();
    await dialog(s).getByText("合成保存失败", { exact: true }).waitFor();
    assert.equal(await dialog(s).getByLabel("外部编号", { exact: true }).inputValue(), "P6-A1");
    assert.equal(await dialog(s).getByRole("button", { name: "取消", exact: true }).isEnabled(), true);
    assert.equal(s.state.writes.length, 1);
  });
  await check("source-dirty-cancel-escape-and-navigation", async () => {
    const s = await session({ empty: true });
    await openSources(s);
    await newSource(s);
    await dialog(s).getByRole("button", { name: "取消", exact: true }).click();
    await dialog(s).getByText("来源关联输入尚未保存", { exact: true }).waitFor();
    await dialog(s).getByRole("button", { name: "继续核对", exact: true }).click();
    await s.page.keyboard.press("Escape");
    await dialog(s).getByText("来源关联输入尚未保存", { exact: true }).waitFor();
    await dialog(s).getByRole("button", { name: "放弃输入", exact: true }).click();
    await s.page.getByRole("dialog").waitFor({ state: "hidden" });
    assert.equal(await s.page.getByRole("dialog").count(), 0);
    await newSource(s);
    await dialog(s).getByRole("button", { name: "取消", exact: true }).click();
    await dialog(s).getByRole("button", { name: "继续核对", exact: true }).click();
    await dialog(s).getByRole("button", { name: "取消", exact: true }).click();
    await dialog(s).getByRole("button", { name: "放弃输入", exact: true }).click();
    await s.page.getByRole("button", { name: /工程结构与清单/ }).last().click();
    assert.equal(s.state.writes.length, 0);
  });
  await check("project-manager-readonly-and-legacy-confirmation-not-fabricated", async () => {
    const s = await session({ role: "project_manager", handler: async ({ p, method, url, json }) => {
      if (p !== "/provenance/sources" || method !== "GET") return false;
      await json({ project_id: url.searchParams.get("project_id"), scope: "source_identity_only", items: [mapping(1, "syn-a", { confirmed_by: null, confirmed_at: null, confirmation_status: "legacy_unknown" })], notes: [] });
      return true;
    } });
    await openSources(s);
    assert.equal(await s.page.getByRole("button", { name: "登记来源关联", exact: true }).count(), 0);
    assert.equal(await s.page.getByRole("button", { name: "追加修订", exact: true }).count(), 0);
    await s.page.getByText("历史确认记录缺失", { exact: true }).waitFor();
    await s.page.getByRole("button", { name: "核对记录", exact: true }).click();
    await dialog(s).getByText("确认时间：未保存，不补作已确认", { exact: true }).waitFor();
    assert.equal(s.state.writes.length, 0);
  });
  await check("source-get-failure-retry-and-target-failure", async () => {
    let sourceFail = true, targetFail = true;
    const s = await session({ empty: true, handler: async ({ p, method, fail }) => {
      if (method !== "GET") return false;
      if (p === "/provenance/sources" && sourceFail) {
        await fail("合成来源加载失败");
        return true;
      }
      if (p === "/provenance/sources/targets" && targetFail) {
        await fail("合成候选加载失败");
        return true;
      }
      return false;
    } });
    await openSources(s);
    await s.page.getByText("合成来源加载失败", { exact: true }).waitFor();
    assert.equal(await s.page.getByRole("button", { name: "登记来源关联", exact: true }).isEnabled(), false);
    sourceFail = false;
    await s.page.getByRole("button", { name: "重试来源关联", exact: true }).click();
    await s.page.getByRole("button", { name: "登记来源关联", exact: true }).click();
    await dialog(s).getByText("合成候选加载失败", { exact: true }).waitFor();
    assert.equal(await dialog(s).getByLabel("当前项目内部对象", { exact: true }).isEnabled(), false);
    targetFail = false;
    await dialog(s).getByRole("button", { name: "重试候选", exact: true }).click();
    await chooseTarget(s, "合成开挖计量任务");
    assert.equal(s.state.writes.length, 0);
  });
  await check("late-project-source-and-candidate-cannot-enter-new-context", async () => {
    const hold = gate(), start = gate();
    const s = await session({ handler: async ({ p, method, url, json, state }) => {
      if (p !== "/provenance/sources" || method !== "GET" || url.searchParams.get("project_id") !== "syn-a") return false;
      start.release();
      await hold.promise;
      await json({ project_id: "syn-a", scope: "source_identity_only", items: [mapping(1, "syn-a", { external_id: "LATE-A-SOURCE" })], notes: [] });
      return true;
    } });
    s.state.holds.push(hold.release);
    await s.page.goto(`${base}/settings/project?tab=sources`);
    await arrived(start);
    await chooseProject(s, "隔离项目 B");
    await s.page.getByRole("button", { name: /来源关联/ }).last().click();
    await s.page.getByRole("list", { name: "来源关联列表" }).getByText("BOQ · PROJECT-B-SOURCE", { exact: true }).waitFor();
    hold.release();
    await s.page.getByRole("button", { name: "登记来源关联", exact: true }).click();
    await chooseTarget(s, "合成开挖计量任务");
    assert.equal(await s.page.getByRole("list", { name: "来源关联列表" }).getByText("BOQ · LATE-A-SOURCE", { exact: true }).count(), 0);
    assert.ok((await dialog(s).getByLabel("当前项目内部对象", { exact: true }).innerText()).includes("ID syn-b-ta"));
    assert.equal(s.state.writes.length, 0);
  });
  await check("late-target-type-response-keeps-manual-P6-selection", async () => {
    const hold = gate(), start = gate();
    const s = await session({ empty: true, handler: async ({ p, url, json }) => {
      if (p !== "/provenance/sources/targets" || url.searchParams.get("target_type") !== "work_task") return false;
      start.release();
      await hold.promise;
      await json({ project_id: "syn-a", target_type: "work_task", items: [{ id: "late-work-task", code: "LATE", name: "迟到计量任务" }], truncated: false });
      return true;
    } });
    s.state.holds.push(hold.release);
    await openSources(s);
    await s.page.getByRole("button", { name: "登记来源关联", exact: true }).click();
    await arrived(start);
    await dialog(s).getByLabel("关联对象类型", { exact: true }).click();
    await s.page.getByRole("option", { name: "P6 作业", exact: true }).click();
    await chooseTarget(s, "合成P6作业");
    hold.release();
    await dialog(s).getByLabel("人工核对说明与依据", { exact: true }).fill("迟到结果隔离核对");
    assert.ok((await dialog(s).getByLabel("当前项目内部对象", { exact: true }).innerText()).includes("合成P6作业"));
    assert.equal(await dialog(s).getByText("迟到计量任务", { exact: false }).count(), 0);
    assert.equal(s.state.writes.length, 0);
  });
  await check("dictionary-first-empty-CAS-and-categories-search", async () => {
    const s = await session({ emptyDictionary: true });
    await openDictionary(s);
    await s.page.getByText("词表版本 0", { exact: true }).waitFor();
    await s.page.getByRole("button", { name: "新增词条", exact: true }).click();
    await dialog(s).getByLabel("词条名称", { exact: true }).fill("新合成队伍");
    assert.equal(s.state.writes.length, 0);
    await dialog(s).getByRole("button", { name: "保存词条", exact: true }).click();
    await s.page.getByRole("list", { name: "分包队伍词条列表" }).getByText("新合成队伍", { exact: true }).waitFor();
    assert.deepEqual(s.state.writes[0].payload, { values: ["新合成队伍"], expected_revision: 0 });
    for (const [name, word] of [["工程量单位", "m³"], ["工序名称", "合成开挖"]]) {
      await s.page.getByRole("tab", { name, exact: true }).click();
      await s.page.getByRole("list", { name: name + "词条列表" }).getByText(word, { exact: true }).waitFor();
      await s.page.getByLabel("搜索" + name + "词条", { exact: true }).fill(word);
      await s.page.getByText("匹配 1 项 / 共 " + (name === "工程量单位" ? 2 : 1) + " 项", { exact: true }).waitFor();
    }
    assert.equal(s.state.writes.length, 1);
  });
  await check("dictionary-conflict-refresh-preserves-new-word-and-other-edit", async () => {
    let first = true;
    const s = await session({ handler: async ({ p, method, state, fail }) => {
      if (p !== "/projects/syn-a/dictionaries/crew" || method !== "PUT" || !first) return false;
      first = false;
      state.configs["syn-a"].categories.crew = { values: ["合成甲队", "合成乙队", "他人追加队伍"], revision: 2, updated_at: null };
      await fail("合成词表被其他人修改", 409);
      return true;
    } });
    await openDictionary(s);
    await s.page.getByRole("button", { name: "新增词条", exact: true }).click();
    await dialog(s).getByLabel("词条名称", { exact: true }).fill("我的新增队伍");
    await dialog(s).getByRole("button", { name: "保存词条", exact: true }).click();
    await dialog(s).getByText("合成词表被其他人修改", { exact: true }).waitFor();
    assert.equal(await dialog(s).getByRole("button", { name: "保存词条", exact: true }).isEnabled(), false);
    await dialog(s).getByRole("button", { name: "刷新版本并保留输入", exact: true }).click();
    await dialog(s).getByText(/最新词表已加载/).waitFor();
    assert.equal(await dialog(s).getByLabel("词条名称", { exact: true }).inputValue(), "我的新增队伍");
    assert.equal(s.state.writes.length, 1);
    await dialog(s).getByRole("button", { name: "保存词条", exact: true }).click();
    await s.page.getByRole("list", { name: "分包队伍词条列表" }).getByText("我的新增队伍", { exact: true }).waitFor();
    assert.deepEqual(s.state.writes[1].payload, { values: ["合成甲队", "合成乙队", "他人追加队伍", "我的新增队伍"], expected_revision: 2 });
  });
  await check("dictionary-replace-delete-confirm-only-words-and-no-merge", async () => {
    const s = await session();
    await openDictionary(s);
    await s.page.getByRole("tab", { name: "工程量单位", exact: true }).click();
    await s.page.getByRole("button", { name: "替换词条", exact: true }).click();
    await dialog(s).getByLabel("待替换词条", { exact: true }).click();
    await s.page.getByRole("option", { name: "立方米", exact: true }).click();
    await dialog(s).getByLabel("目标词条", { exact: true }).fill("m³");
    await dialog(s).getByRole("button", { name: "预览替换", exact: true }).click();
    assert.equal(s.state.writes.length, 0);
    await dialog(s).getByText(/已保存日报和报告保持原样，不进行单位换算/).waitFor();
    await dialog(s).getByRole("button", { name: "确认替换词条", exact: true }).click();
    await s.page.getByRole("list", { name: "工程量单位词条列表" }).getByText("m³", { exact: true }).waitFor();
    assert.deepEqual(s.state.writes[0].payload, { values: ["m³"], expected_revision: 1 });
    await s.page.getByRole("button", { name: "删除词条 m³", exact: true }).click();
    assert.equal(s.state.writes.length, 1);
    await dialog(s).getByRole("button", { name: "确认删除词条", exact: true }).click();
    await s.page.getByText("此类别暂无词条。", { exact: true }).waitFor();
    assert.deepEqual(s.state.writes[1].payload, { values: [], expected_revision: 2 });
  });
  await check("dictionary-load-failure-busy-failure-preserves-input", async () => {
    let readFail = true;
    const hold = gate(), start = gate();
    const s = await session({ handler: async ({ p, method, fail }) => {
      if (p.endsWith("/config-view") && readFail) {
        await fail("合成词表加载故障");
        return true;
      }
      if (p === "/projects/syn-a/dictionaries/crew" && method === "PUT") {
        start.release();
        await hold.promise;
        await fail("合成词表保存故障");
        return true;
      }
      return false;
    } });
    s.state.holds.push(hold.release);
    await openDictionary(s);
    await s.page.getByText("合成词表加载故障", { exact: true }).waitFor();
    assert.equal(await s.page.getByRole("button", { name: "新增词条", exact: true }).isEnabled(), false);
    readFail = false;
    await s.page.getByRole("button", { name: "重试加载", exact: true }).click();
    await s.page.getByRole("button", { name: "新增词条", exact: true }).click();
    await dialog(s).getByLabel("词条名称", { exact: true }).fill("失败保留词条");
    await dialog(s).getByRole("button", { name: "保存词条", exact: true }).click();
    await arrived(start);
    assert.equal(await dialog(s).getByRole("button", { name: "取消", exact: true }).isEnabled(), false);
    assert.equal(await dialog(s).getByLabel("词条名称", { exact: true }).isEnabled(), false);
    hold.release();
    await dialog(s).getByText("合成词表保存故障", { exact: true }).waitFor();
    assert.equal(await dialog(s).getByLabel("词条名称", { exact: true }).inputValue(), "失败保留词条");
    assert.equal(s.state.writes.length, 1);
  });
  await check("dictionary-incomplete-version-is-not-zero-or-writable", async () => {
    const s = await session({ handler: async ({ p, json }) => {
      if (!p.endsWith("/config-view")) return false;
      const v = config();
      delete v.categories.crew.revision;
      await json(v);
      return true;
    } });
    await openDictionary(s);
    await s.page.getByText(/词表版本信息不完整，未开放修改/).waitFor();
    assert.equal(await s.page.getByRole("button", { name: "新增词条", exact: true }).isEnabled(), false);
    assert.equal(s.state.writes.length, 0);
  });
  await check("phone390-source-history-form-and-word-draft-no-overflow", async () => {
    const s = await session({ phone: true });
    await openSources(s);
    await overflow(s);
    await s.page.getByRole("button", { name: "核对记录", exact: true }).click();
    await overflow(s);
    await dialog(s).getByRole("button", { name: "关闭记录", exact: true }).click();
    await newSource(s);
    await overflow(s);
    await dialog(s).getByRole("button", { name: "取消", exact: true }).click();
    await overflow(s);
    await dialog(s).getByRole("button", { name: "放弃输入", exact: true }).click();
    await s.page.getByRole("button", { name: /数据字典/ }).last().click();
    await s.page.getByRole("tab", { name: "分包队伍", exact: true }).waitFor();
    await overflow(s);
    await s.page.getByRole("button", { name: "新增词条", exact: true }).click();
    await dialog(s).getByLabel("词条名称", { exact: true }).fill("手机词条");
    await overflow(s);
    assert.equal(s.state.writes.length, 0);
  });
  await check("same-project-token-rotation-rejects-late-source-GET", async () => {
    const hold = gate(), started = gate();
    const s = await session({ handler: async ({ p, method, req, json }) => {
      if (p !== "/provenance/sources" || method !== "GET") return false;
      const old = req.headers().authorization === "Bearer synthetic-ui-token";
      if (old) {
        started.release();
        await hold.promise;
      }
      await json({ project_id: "syn-a", scope: "source_identity_only", items: [mapping(1, "syn-a", { external_id: old ? "OLD-ACCOUNT-GET" : "NEW-AUTH-GET" })], notes: [] });
      return true;
    } });
    s.state.holds.push(hold.release);
    await s.page.goto(`${base}/settings/project?tab=sources`);
    await arrived(started);
    await rotateAccount(s, true);
    await s.page.getByRole("list", { name: "来源关联列表" }).getByText("BOQ · NEW-AUTH-GET", { exact: true }).waitFor();
    const response = s.page.waitForResponse((r) => r.url().includes("/provenance/sources") && r.request().headers().authorization === "Bearer synthetic-ui-token");
    hold.release();
    await settleResponse(s, await response);
    assert.equal(await s.page.getByText("BOQ · OLD-ACCOUNT-GET", { exact: true }).count(), 0);
    await s.page.getByRole("list", { name: "来源关联列表" }).getByText("BOQ · NEW-AUTH-GET", { exact: true }).waitFor();
    assert.equal(s.state.writes.length, 0);
    assert.ok(s.state.requests.filter((r) => r.path === "/provenance/sources").every((r) => r.params.project_id === "syn-a"));
  });
  await check("same-project-token-rotation-rejects-late-dictionary-GET", async () => {
    const hold = gate(), started = gate();
    const s = await session({ handler: async ({ p, req, json }) => {
      if (!p.endsWith("/config-view")) return false;
      const old = req.headers().authorization === "Bearer synthetic-ui-token";
      if (old) {
        started.release();
        await hold.promise;
      }
      const data = config();
      data.categories.crew = { values: [old ? "旧身份迟到词条" : "新身份独立词条"], revision: old ? 99 : 2, updated_at: null };
      await json(data);
      return true;
    } });
    s.state.holds.push(hold.release);
    await openDictionary(s);
    await arrived(started);
    await rotateAccount(s, true);
    await s.page.getByRole("list", { name: "分包队伍词条列表" }).getByText("新身份独立词条", { exact: true }).waitFor();
    const response = s.page.waitForResponse((r) => r.url().endsWith("/config-view") && r.request().headers().authorization === "Bearer synthetic-ui-token");
    hold.release();
    await settleResponse(s, await response);
    assert.equal(await s.page.getByText("旧身份迟到词条", { exact: true }).count(), 0);
    await s.page.getByText("词表版本 2", { exact: true }).waitFor();
    assert.equal(s.state.writes.length, 0);
    assert.ok(s.state.requests.filter((r) => r.path.endsWith("/config-view")).every((r) => r.path === "/projects/syn-a/dictionaries/config-view"));
  });
  await check("same-project-new-account-rejects-old-candidate-and-keeps-new-busy", async () => {
    const oldHold = gate(), oldStarted = gate(), newHold = gate(), newStarted = gate();
    const s = await session({ handler: async ({ p, req, json }) => {
      if (p !== "/provenance/sources/targets") return false;
      const old = req.headers().authorization === "Bearer synthetic-ui-token";
      if (old) {
        oldStarted.release();
        await oldHold.promise;
      } else {
        newStarted.release();
        await newHold.promise;
      }
      await json({ project_id: "syn-a", target_type: "work_task", items: [{ id: old ? "old-account-task" : "new-account-task", name: old ? "旧身份候选" : "新身份计量任务", code: old ? "OLD" : "NEW", unit: "m³", import_id: null, workpoint_id: "syn-a-wp", metric_code: "quantity" }], truncated: false });
      return true;
    } });
    s.state.holds.push(oldHold.release, newHold.release);
    await openSources(s);
    await s.page.getByRole("button", { name: "登记来源关联", exact: true }).click();
    await arrived(oldStarted);
    await rotateAccount(s, false);
    await s.page.getByRole("button", { name: "登记来源关联", exact: true }).click();
    await arrived(newStarted);
    const response = s.page.waitForResponse((r) => r.url().includes("/sources/targets") && r.request().headers().authorization === "Bearer synthetic-ui-token");
    oldHold.release();
    await settleResponse(s, await response);
    assert.equal(await dialog(s).getByLabel("当前项目内部对象", { exact: true }).isEnabled(), false);
    newHold.release();
    await chooseTarget(s, "新身份计量任务");
    assert.ok((await dialog(s).getByLabel("当前项目内部对象", { exact: true }).innerText()).includes("新身份计量任务"));
    assert.equal(await dialog(s).getByText("旧身份候选", { exact: false }).count(), 0);
    assert.equal(s.state.writes.length, 0);
  });
  await check("same-project-token-rotation-old-source-save-cannot-close-new-draft", async () => {
    const hold = gate(), started = gate();
    const s = await session({ empty: true, handler: async ({ p, method, payload, json }) => {
      if (p !== "/provenance/sources" || method !== "POST") return false;
      started.release();
      await hold.promise;
      await json({ scope: "source_identity_only", mapping: mapping(1, "syn-a", { ...payload, external_id: "OLD-SAVE-RESULT" }), notes: [] });
      return true;
    } });
    s.state.holds.push(hold.release);
    await openSources(s);
    await newSource(s);
    await confirmSource(s);
    await arrived(started);
    await rotateAccount(s, true);
    await s.page.getByRole("button", { name: "登记来源关联", exact: true }).click();
    await dialog(s).getByLabel("外部编号", { exact: true }).fill("NEW-IDENTITY-DRAFT");
    const response = s.page.waitForResponse((r) => r.url().includes("/provenance/sources") && r.request().method() === "POST");
    hold.release();
    await settleResponse(s, await response);
    assert.equal(await dialog(s).getByLabel("外部编号", { exact: true }).inputValue(), "NEW-IDENTITY-DRAFT");
    assert.equal(await dialog(s).getByRole("button", { name: "取消", exact: true }).isEnabled(), true);
    assert.equal(await s.page.getByText("来源关联已记录，旧修订保留；实绩和价格未更改", { exact: true }).count(), 0);
    assert.equal(s.state.writes.length, 1);
  });
  await check("same-project-new-token-old-dictionary-save-cannot-close-new-draft", async () => {
    const hold = gate(), started = gate();
    const s = await session({ handler: async ({ p, method, json }) => {
      if (p !== "/projects/syn-a/dictionaries/crew" || method !== "PUT") return false;
      started.release();
      await hold.promise;
      await json({ category: "crew", values: ["旧身份保存回包"], revision: 2 });
      return true;
    } });
    s.state.holds.push(hold.release);
    await openDictionary(s);
    await s.page.getByRole("button", { name: "新增词条", exact: true }).click();
    await dialog(s).getByLabel("词条名称", { exact: true }).fill("旧身份在途输入");
    await dialog(s).getByRole("button", { name: "保存词条", exact: true }).click();
    await arrived(started);
    await rotateAccount(s, true);
    await s.page.getByRole("button", { name: "新增词条", exact: true }).click();
    await dialog(s).getByLabel("词条名称", { exact: true }).fill("新身份未保存输入");
    const response = s.page.waitForResponse((r) => r.url().endsWith("/dictionaries/crew") && r.request().method() === "PUT");
    hold.release();
    await settleResponse(s, await response);
    assert.equal(await dialog(s).getByLabel("词条名称", { exact: true }).inputValue(), "新身份未保存输入");
    assert.equal(await dialog(s).getByRole("button", { name: "取消", exact: true }).isEnabled(), true);
    assert.equal(await s.page.getByText("词条已加入词表", { exact: true }).count(), 0);
    assert.equal(s.state.writes.length, 1);
  });
  await check("old-source-conflict-refresh-cannot-change-new-identity-draft", async () => {
    const hold = gate(), started = gate();
    let refreshing = false;
    const s = await session({ handler: async ({ p, method, req, json, fail }) => {
      if (p === "/provenance/sources" && method === "POST") {
        await fail("合成需刷新来源版本", 409);
        return true;
      }
      if (p !== "/provenance/sources" || method !== "GET") return false;
      const old = req.headers().authorization === "Bearer synthetic-ui-token";
      if (old && refreshing) {
        started.release();
        await hold.promise;
      }
      await json({ project_id: "syn-a", scope: "source_identity_only", items: [mapping(old && refreshing ? 2 : 1, "syn-a", { external_id: old ? "BOQ-001" : "NEW-REFRESH-ACCOUNT" })], notes: [] });
      return true;
    } });
    s.state.holds.push(hold.release);
    await openSources(s);
    await s.page.getByRole("button", { name: "追加修订", exact: true }).click();
    await dialog(s).getByLabel("人工核对说明与依据", { exact: true }).fill("旧身份冲突输入");
    await confirmSource(s);
    await dialog(s).getByText("合成需刷新来源版本", { exact: true }).waitFor();
    refreshing = true;
    await dialog(s).getByRole("button", { name: "刷新关联并保留输入", exact: true }).click();
    await arrived(started);
    await rotateAccount(s, true);
    await s.page.getByRole("list", { name: "来源关联列表" }).getByText("BOQ · NEW-REFRESH-ACCOUNT", { exact: true }).waitFor();
    await s.page.getByRole("button", { name: "登记来源关联", exact: true }).click();
    await dialog(s).getByLabel("外部编号", { exact: true }).fill("NEW-REFRESH-DRAFT");
    await dialog(s).getByLabel("人工核对说明与依据", { exact: true }).fill("新身份说明保留");
    const response = s.page.waitForResponse((r) => r.url().includes("/provenance/sources") && r.request().method() === "GET" && r.request().headers().authorization === "Bearer synthetic-ui-token");
    hold.release();
    await settleResponse(s, await response);
    assert.equal(await dialog(s).getByLabel("外部编号", { exact: true }).inputValue(), "NEW-REFRESH-DRAFT");
    assert.equal(await dialog(s).getByLabel("人工核对说明与依据", { exact: true }).inputValue(), "新身份说明保留");
    assert.equal(await dialog(s).getByText(/最新治理修订为 2/).count(), 0);
    assert.equal(s.state.writes.length, 1);
  });
  await check("old-dictionary-conflict-refresh-cannot-change-new-identity-input", async () => {
    const hold = gate(), started = gate();
    let refreshing = false;
    const s = await session({ handler: async ({ p, method, req, json, fail }) => {
      if (p === "/projects/syn-a/dictionaries/crew" && method === "PUT") {
        await fail("合成需刷新词表版本", 409);
        return true;
      }
      if (!p.endsWith("/config-view")) return false;
      const old = req.headers().authorization === "Bearer synthetic-ui-token";
      if (old && refreshing) {
        started.release();
        await hold.promise;
      }
      const data = config();
      data.categories.crew = { values: [old ? "旧身份词表" : "新身份刷新词表"], revision: old && refreshing ? 88 : old ? 1 : 7, updated_at: null };
      await json(data);
      return true;
    } });
    s.state.holds.push(hold.release);
    await openDictionary(s);
    await s.page.getByRole("button", { name: "新增词条", exact: true }).click();
    await dialog(s).getByLabel("词条名称", { exact: true }).fill("旧身份冲突词条");
    await dialog(s).getByRole("button", { name: "保存词条", exact: true }).click();
    await dialog(s).getByText("合成需刷新词表版本", { exact: true }).waitFor();
    refreshing = true;
    await dialog(s).getByRole("button", { name: "刷新版本并保留输入", exact: true }).click();
    await arrived(started);
    await rotateAccount(s, true);
    await s.page.getByRole("list", { name: "分包队伍词条列表" }).getByText("新身份刷新词表", { exact: true }).waitFor();
    await s.page.getByRole("button", { name: "新增词条", exact: true }).click();
    await dialog(s).getByLabel("词条名称", { exact: true }).fill("新身份词条保留");
    const response = s.page.waitForResponse((r) => r.url().endsWith("/config-view") && r.request().headers().authorization === "Bearer synthetic-ui-token");
    hold.release();
    await settleResponse(s, await response);
    assert.equal(await dialog(s).getByLabel("词条名称", { exact: true }).inputValue(), "新身份词条保留");
    assert.equal(await dialog(s).getByText(/最新词表已加载/).count(), 0);
    await dialog(s).getByText("隔离项目 A · 分包队伍 · 词表版本 7", { exact: true }).waitFor();
    assert.equal(s.state.writes.length, 1);
  });
  await check("live-storage-token-invalidates-response-before-auth-render", async () => {
    const hold = gate(), started = gate();
    const s = await session({ empty: true, handler: async ({ p, method, json }) => {
      if (p !== "/provenance/sources" || method !== "GET") return false;
      started.release();
      await hold.promise;
      await json({ project_id: "syn-a", scope: "source_identity_only", items: [mapping(1, "syn-a", { external_id: "SYNC-INVALIDATED-RESULT" })], notes: [] });
      return true;
    } });
    s.state.holds.push(hold.release);
    await s.page.goto(`${base}/settings/project?tab=sources`);
    await arrived(started);
    await s.page.evaluate(() => {
      if (localStorage.getItem("token") !== "synthetic-ui-token") throw new Error("Synthetic only");
      localStorage.setItem("token", "synthetic-sync-invalidated");
    });
    const response = s.page.waitForResponse((r) => r.url().includes("/provenance/sources") && r.request().method() === "GET");
    hold.release();
    await settleResponse(s, await response);
    assert.equal(await s.page.getByText("BOQ · SYNC-INVALIDATED-RESULT", { exact: true }).count(), 0);
    assert.equal(s.state.writes.length, 0);
  });
} finally {
  results.finished_at = (new Date()).toISOString();
  results.passed = results.cases.filter((c) => c.passed).length;
  results.total = results.cases.length;
  fs.writeFileSync(path.join(out, "results.json"), JSON.stringify(results, null, 2));
  for (const s of sessions) {
    s.state.holds.forEach((r) => r());
    await s.context.close();
  }
  await browser.close();
}
console.log(`${results.passed}/${results.total} isolated governance UI cases passed`);
if (results.passed !== results.total) process.exitCode = 1;
