export const States = Object.freeze({
  queued: "等待执行", waiting: "等待额度", done: "已完成", failed: "执行失败",
});

export const Actions = Object.freeze({
  create_case: "登记资料", enqueue: "提交执行", wait: "等待额度", done: "执行完成", failed: "执行失败", review: "复核签署",
});
