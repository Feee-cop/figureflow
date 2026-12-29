# 图序本机接入说明

独立客户端不需要供应方科研排版 Skill。把整个 figureflow-client 目录装进 Agent 的 Skills 目录，再在可信 Python 3.10+ 环境中安装依赖：

    python -m pip install -r requirements.txt

网络请求只用标准库；Pillow 用于图片校验，python-pptx 用于本机 PowerPoint 组装。

建一个材料工作目录，包含 `manifest.json`、`paper.pdf` 和 `assets/`。ZIP 只包含所登记文件。图片名用 ASCII 英文、数字、点、连字符和下划线，后缀为小写 png、jpg 或 jpeg。图件的 source 要能回到作者提供的页码和面板，不是上屏文案。page_count 是目标幻灯片页数，不是 PDF 页数。

```json
{"schema":1,"title":"论文题名","page_count":12,"figures":[{"file":"assets/fig2a.png","source":"PDF 第 5 页，Fig. 2a"}]}
```

**没有密钥或额度不足：** 前往[图序官网](https://figureflow.fig-svg.top/) 获取密钥或充值。密钥需安全配置到 FIGUREFLOW_KEY，禁止在命令、回执、日志里输出明文；充值到账后运行 balance 核对额度。用户自行处理充值，客户端不代付、不新建重复订单。

在实际使用的 shell 中提前通过安全方式设置 `FIGUREFLOW_KEY`；这里不展示明文密钥录入命令。如果不是本机预览，设置操作者已核实的 `FIGUREFLOW_URL`。命令中的文件名按当前工作目录替换：

```text
python scripts/figureflow_client.py balance
python scripts/figureflow_client.py status order.json
```

## 客户页数确认、提交与续查

新订单按确认的 PPT 页数收费：1–12 页整单 ¥8.00；第 13 页起，超出 12 页的部分每页加 ¥1.00（13 页 ¥9.00，24 页 ¥20.00）。服务端决定每笔订单的实际预占和扣除；现有订单以自身回执和服务端保存的金额为准，客户端不会按新价重算。

取证并生成含暂定页数的 manifest 后，先启动原版 PPT Master 两步契约：

    python scripts/figureflow_pptmaster_contract.py ./evidence ./figureflow-order

请客户在原版 PPT Master 第一屏确认 16:9 和自由设计；在第二屏填写唯一整数页数并确认最终方案。读取真实回执，绑定 PDF 和证据清单，不上传、不预占额度，不露出后台。已经获得订单号的旧单继续查原回执，不再弹此页面。

初次提交前核实论文和图件的对外上传授权、目标页数及上传和预占额度授权。页数由客户确认，实际上传材料中的页数必须相符。以下以 12 页为示例；只对用户授权上传、预占额度的订单使用授权参数，不需要另外确认金额：

    python scripts/figureflow_client.py workflow ./evidence ./figureflow-order --authorized-submit --wait-seconds 30

这会在工作目录中保留 submission.zip 和 order.json。服务器排版尚未完成时返回 queued 或 working，不造布局或 PPTX。已收到任务号之后只需在原目录续跑：

    python scripts/figureflow_client.py workflow ./evidence ./figureflow-order

排版就绪后保存 layout.json、output.pptx 和 completed.json。重复执行原命令不会再次提交、扣额度或覆盖成稿；如果第一次响应丢失，确实有原次授权时同目录运行带授权参数的原命令。没有网络响应不能当作未提交，不能删除回执或换目录规避原订单。若任务明确失败，先核查服务端和额度；要新建订单必须重新获得明确授权。

等待参数可省略，默认查一次即返回；最长额外轮询 300 秒，不是服务排版时限。用户改用另一台电脑时，请一并安全转移原 ZIP、回执及已完成的文件，并沿用同一服务地址。

## 格式与故障恢复

提交（POST /api/v1/jobs）之前先保存订单回执的服务地址、SHA-256 指纹和幂等键；成功后补记任务编号。网络中断时按原命令重试，必须用同一 ZIP、同一回执；不可覆盖原 ZIP 或删除回执重来。HTTP 错误保留状态码并不打印服务端返回内容，避免把敏感信息误写进日志。

排版 JSON 是固定 16:9 的场景对象：schema 为 1，job_id 与回执一致，slides 数组的数量与清单一致。每页有 background（RRGGBB）和按层次顺序排列的 elements（底层在前）。box 为 x/y/w/h 的 0 到 1 相对尺寸。type 为 text（带 text、pt、color、bold）、rect（带 color）和 image（带原 ZIP 内的已登记 file）；拒绝链接到远程或任意文件。text 和 rect 创建原生 PowerPoint 对象，image 按比例在框内居中。导出的美观和证据准确性必须另行实看验收。

客户包不含服务端、运营命令、私有版式库或管理员凭据。客户工作目录里的布局文件不能替代服务端返回；即使本地已有布局，交付前也必须核对当前订单状态与服务端布局。

workflow 的最终 JSON 同时返回排版 JSON 路径 `layout`、PPTX 路径和 `credits_at_delivery`（`used_credits` 本单实际扣除、`available_credits` 交付时可用额度）。二者直接依据订单和余额接口，保留两位小数，不改动布局 JSON 原格式。再次领取时显示原交付快照；需实时查看时用 balance。其他订单的预占不等于本单已扣除。


默认图序服务：https://figureflow.fig-svg.top。无需手动设定 FIGUREFLOW_URL；已设的环境变量或命令的 --endpoint 仍优先。密钥请单独私发，ZIP 不包含密钥。
