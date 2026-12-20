# 图序客户侧：原文取证与精准裁图

适用范围只有取证、裁图、提交与收回 JSON。不要在取证表里写幻灯片页码、自己编的上屏结论、SVG 或元素选择。排版和最终上屏文字留给图序运营端；运营端默认蓝灰图证。旧订单按原 ZIP／回执续跑，不能用新打包的取证 ZIP 替换旧订单。

1. 原文取证：运行 `python scripts/figureflow_evidence.py inspect 原文.pdf --page 3 --output page3.json`。页码从 1 开始，指物理 PDF 页而不是期刊纸面页码。保留原文、图号／面板、比较双方、数据与单位、组别及条件；只有原文出现的项目才填写。观察图上无法精确读出的数，不当作原始定量。若为扫描页而文本无法核对，先人工找可核对版本；不要让程序假报通过。

```json
{"schema":1,"items":[{"id":"E01","kind":"figure","pdf_page":3,"source_fragment":"原文中能定位到的确切短段","locator":"Results 或 figure legend","figure":"Fig. 1","panel":"A","crop":"assets/fig1a.png"}]}
```

其余有依据时可加 measure、comparison、value、unit、sample_context、condition、uncertainty。每张上传图至少和一条原文证据对应。不提供论文之外的生物实验操作建议。

2. 看整页再裁：用 `python scripts/figureflow_crop.py preview 原文.pdf 3 page3.png`，核对页面旋转、实际图号、视觉坐标及 PDF 指纹。把真实框写入 crop-plan.json；框用渲染视觉方向的点、左上为原点，顺序左／上／右／下。下列数值只是格式样例，不能照用。

```json
{"schema":1,"paper_sha256":"填完整真实 PDF SHA-256","crops":[{"file":"assets/fig1a.png","panel":"Fig. 1A","pdf_page":3,"pdf_box":[65,140,420,460],"dpi":216}]}
```

运行 `python scripts/figureflow_crop.py crop 原文.pdf crop-plan.json evidence`，输出到新目录。记录原文件、来源页、原坐标、分辨率、边缘提示与 PNG 指纹。图号、坐标、轴刻度、图例、比例尺、组名和标记必须同时核对；含邻图或缺图例时回原页换框，不能给裁图补画一条轴或凭猜测裁边。程序永远不替人签和不发布材料。

3. 实际看原页与 PNG 后写 crop-review.json。已核到真实证据且没有漏裁的图才可写 pass；边缘提示要在 note 交代如何查证，不得照抄通用的“完整”。清单样例同样不是批准。

```json
{"schema":1,"reviewer":"实际核看者标识","figures":[{"file":"assets/fig1a.png","status":"pass","note":"写清该图保留了哪些图例、组名、单位以及边缘如何对照"}]}
```

4. 先以建议页数封成接入清单（下方 12 页仅为示例）：`python scripts/figureflow_prepare.py evidence evidence-items.json crop-review.json --crop-plan crop-plan.json --title "论文题名" --pages 12`。会重新读 PDF 找证据片段、从同版 PDF 按原框复裁，逐图核验实际像素及文件指纹，并把证据与裁图出处合进 manifest.json。只发送必要清单、PDF 和登记的原图；不发送预览、截图、私有目录或密钥。准备好后启动 PPT Master 原版的两步契约，再按 Skill 使用带授权的 workflow，在同一工作目录续跑等待排版结果。
