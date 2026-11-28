import { api } from "../api/workbench.js";
import { empty, pageHeading, section } from "../components/common/panel.js";
import { status } from "../components/common/status.js";
import { table } from "../components/common/table.js";
import { poll } from "../hooks/poll.js";
import { el } from "../utils/dom.js";
import { time } from "../utils/format.js";

const ACTIVE = new Set(["queued", "waiting"]);

function headline(run) {
  if (run.status === "queued") return "后台正在处理，页面会自动更新。";
  if (run.status === "waiting") return run.wait_reason || "等待片区额度，页面会自动更新。";
  return run.failure || run.result?.summary;
}

function deduction(run) {
  if (run.status !== "done" || run.quota_cost === null) return null;
  const quota = run.result?.quota;
  return el("p", {class: "quota"},
    `实际扣额 ${run.quota_cost} 份 · ${quota?.district ?? ""} ${run.quota_day} 当日额度`);
}

function reportState(run) {
  return el("div", {class: "stack", id: "run-state"}, status(run.status),
    el("p", {}, headline(run)), deduction(run),
    run.status === "done" ? el("a", {class: "button", href: `#evidence/${run.id}`}, "查看业务证据") : null);
}

export async function runsPage(config, route, signal) {
  const items = await api.runs();
  const latest = route.id ? await api.run(route.id, signal) : items[0];
  const detail = latest ? reportState(latest) : empty("进入资料页，选用一个业务样本并提交执行。");
  async function refresh() {
    try {
      const next = await api.run(latest.id, signal);
      if (!signal.aborted) {
        detail.replaceChildren(...reportState(next).childNodes);
        const badge = document.querySelector(`[data-run="${next.id}"] .status`);
        if (badge) badge.replaceWith(status(next.status));
      }
      return ACTIVE.has(next.status);
    } catch (error) {
      if (!signal.aborted) detail.append(el("p", {role: "alert"}, error.message));
      return false;
    }
  }
  if (latest && ACTIVE.has(latest.status)) poll(refresh, signal);
  return el("div", {class: "page"},
    pageHeading(config.modules[2], config.parameter_label),
    latest ? section(latest.case_title, detail) : detail,
    section("执行批次", items.length ? table(["资料", "编号", "参数", "类别", "状态", "扣额", "提交时间"],
      items.map(run => [el("a", {"data-run": run.id, href: `#runs/${run.id}`}, run.case_title), run.id,
        run.parameter, run.urgent ? "急查" : "普通", el("span", {"data-run": run.id}, status(run.status)),
        run.quota_cost ?? "—", time(run.created_at)]), "执行批次") :
      empty("暂无执行记录。")));
}
