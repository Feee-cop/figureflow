# 图序 FigureFlow

**把图文丰富的科研文献，做成可编辑的蓝白科研 PPT。**

适合做组会汇报和文献分享。选一篇有实验图、数据图表或机制示意图的 **论文 PDF** 上传；目前只提供**蓝白风格**模板。

[进入图序官网](https://figureflow.fig-svg.top/) · [查看 PPT 样张](https://figureflow.fig-svg.top/#samples)

> **新任务上传时间（北京时间）：每日 08:00–24:00。**  
> 00:00–08:00 只暂停上传新任务；官网浏览、下载，以及已有任务的查询和领取不受影响。

## 开始使用

1. 在图序官网联系充值。确认到账后领取密钥；**使用图序 Skill 需要额度**。
2. 在 DeepSeek、WorkBuddy 等支持 Skill 的国产 AI 工具中配置图序 Skill 和密钥。
3. 上传图文丰富的论文 PDF。已提交的订单可照常查询，不用重传。
4. Windows 桌面 PowerPoint 收到返还结果后先做[鼠标集群绘制](references/mouse-cluster-drawing.md)，画完才在对话框收到可编辑 PPT。

**Codex 用户**：可以搜索 `scientific-paper-ppt` Skill。

## 使用仓库源码

本仓库只发布图序客户侧源码，不带运营端或第三方素材库。使用两步确认时，请从[官网下载客户端](https://figureflow.fig-svg.top/#upload)，将其中的 vendor/ppt-master/ 放到源码目录的同名位置。Python 依赖见 [requirements.txt](requirements.txt)，完整用法见 [SKILL.md](SKILL.md)。

## 实际样张

![图序蓝白风格样张：论文原图与对应的结果说明](assets/preview.webp)

图件来自 [Liang 等，Nature Communications 15, 4393 (2024)](https://doi.org/10.1038/s41467-024-48622-5)，[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)；原图经裁切并重新排版。

## 常见问题

- **没有密钥或额度不足？** 前往[图序官网](https://figureflow.fig-svg.top/) 获取密钥或充值，充值到账后再查额度并继续原订单。

- **怎么收费？** 按确认的 PPT 页数计费：1–12 页整单 ¥8.00；从第 13 页起，超出 12 页的部分每页加 ¥1.00。例如，13 页 ¥9.00，24 页 ¥20.00。已建立订单按原订单金额处理。
- **哪类 PDF 更适合？** 有清晰实验图、图例和数据的文献更适合。以正文为主、几乎没有图的文章不推荐。
- **现在能选其他风格吗？** 暂不支持，目前只有蓝白风格。
- **PPT 能继续改吗？** 可以。交付的 PowerPoint 文字可继续编辑，论文原图保留为图片。

## 关注作者

打开抖音搜索 **pppi**（抖音号 **90663687063**），或扫下方关注码，查看更多 PPT 制作效果。

<img src="assets/douyin.png" alt="作者 pppi 的抖音关注码" width="235">
