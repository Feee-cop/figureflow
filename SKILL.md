---
name: figureflow-client
description: 图序科研 PPT 客户侧。建议并由用户确认页数，准备原文证据和精准裁图，提交后领取排版 JSON，完成本机鼠标集群绘制再发可编辑 PPTX。只在用户指定图序或 FigureFlow 时使用；不做排版、试排验收或完单。
---

# 图序客户侧 v1.6.6

1. **第一步契约：页数由客户确认。** 通读论文图证和汇报需求，建议页数并说明理由；不定逐页结构。先按第 2 项准备原文和临时建议页数，再跑 `python scripts/figureflow_pptmaster_contract.py ./evidence ./figureflow-order`。让客户在弹出的本机页面亲自确认；Agent 不代点、不手写回执。确认后按系统额度规则提交，不另报金额或要求确认报价。第二阶段原版回执把已确认的确切页数同步到清单；订单建立后不得自行改页数。
2. **准备原文材料。** 按 [取证与精准裁图](references/evidence-intake.md) 提取证据、保留原图，并对照 PDF 核验坐标、面板号、图例、单位、组名与比例尺。不以转述稿、页级结论、生成图或截图文字代替原文图证。
3. **按确认页数提交。** 使用 [接入说明](references/api.md) 中的 workflow 命令。环境变量 FIGUREFLOW_KEY 只给指定服务，不写入命令、回执和日志。新订单用新的目录；原订单查询或重试必须用原 ZIP 和回执，避免重复扣费。没有密钥或密钥无效时，提示用户访问[图序官网](https://figureflow.fig-svg.top/) 获取密钥并安全配置 FIGUREFLOW_KEY；可用额度不足（包括 HTTP 402）时，提示用户访问同一官网充值。由用户自行完成获取密钥或充值，到账/配置后使用 balance 复查，再按原订单规则继续；不得代用户充值或重复提交。新订单按确认的 PPT 页数计费：1–12 页整单 ¥8.00，从第 13 页起每超出一页加 ¥1.00。实际预占与扣除以服务端为准；续查已有订单时不按新规则重算。
4. **试排验收由排版方走。** 排版方用最新「蓝灰图证」完成 SVG/CSV 选型、图文排版和试排验收。客户端没有领取排版任务、提交布局或完单入口。不得切换到排版方身份，不得用本机脚本生成版式、自己验收、改订单状态或打开运营目录。即使在同一台电脑上能看到相关工具，也不属于客户任务范围。
5. **领取而非自行制作。** queued / working 时只报告正在等待；服务明确 ready 后，从同笔订单接口领取服务端布局，并原样转换成可编辑 PPTX。本机出现 layout.json、PPTX 或预览图，不代表已完成。组装文件仅作本机绘制输入，不先发到对话；有问题交排版方处理，不自改官方稿。

6. **先鼠标集群绘制，后发文件。** 返还同笔 JSON 并本机组装后，按 [鼠标集群绘制](references/mouse-cluster-drawing.md) 直接启动本机鼠标集群绘制，不插入人工验收。只有看得到的绘制结束且副本已保存，才在原对话发这份 PPTX；未结束不提前发静态 PPT 或链接。

最终消息一并返回已绘制保存的 PPTX、原始排版 JSON，以及服务端实际扣除的额度和交付时账户可用额度。只称「额度」，不用人民币金额。轮询中的预占不算扣除；未成功交付不要报已消耗额度。

发给图序服务器的 ZIP 包含最终清单、论文 PDF、清单登记的原图，以及原版 PPT Master 两步确认的六份原始附件：confirm_ui/recommendations.stage1.json、confirm_ui/recommendations.stage2.json、confirm_ui/template_selection.json、confirm_ui/result.json、confirm_ui/session.json、pptmaster-order-contract.json。清单保留 design_contract 摘要；不发送密钥、操作日志、浏览器记录、PPTX、排版 JSON、试排、未登记图片或目录。北京时间 00:00–08:00 只暂停新订单提交，查询和领取已完成任务不受影响；已有订单继续使用原 ZIP 和回执。客户只启动原版确认，不调用其中的制稿或导出工具。


默认图序服务：https://figureflow.fig-svg.top。无需手动设定 FIGUREFLOW_URL；已设的环境变量或命令的 --endpoint 仍优先。密钥请单独私发，ZIP 不包含密钥。
