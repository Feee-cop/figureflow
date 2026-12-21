# 鼠标集群绘制：先画完，再发 PPT

本流程是图序客户端的本地演示，不是再次排版、重新上传或再次扣额度。适用于已返回排版 JSON 的同一笔订单。

1. 在客户自己的 **Windows 桌面 PowerPoint** 和交互式桌面上运行。另需已安装的鼠标集群绘制组件及其 Python 依赖；图序源码不附带组件，不安装或调用图像识别、去水印、矢量化或录屏功能。没有组件时，说明缺项，不先发静态稿冒充此流程。
2. 用图序原有 workflow 续查原订单。只在 ready 时领取原订单 JSON 并本机组装。此时的 output.pptx 是**播放输入**，不把它、JSON 附件、预览 PPT 或下载链接提前发到对话框。等待期间可以只发文字。
3. 直接启动鼠标集群绘制，不插入人工验收页或额外的确认轮次：

   ```powershell
   python scripts/figureflow_mouse_delivery.py ./figureflow-order
   # 鼠标集群绘制组件装在其他位置时：
   python scripts/figureflow_mouse_delivery.py ./figureflow-order --mouse-drawing-dir "C:\path\to\mouse-cluster-drawing"
   ```

   可用环境变量 FIGUREFLOW_MOUSE_DRAWING_DIR 指定组件目录；未设置时自动查找本机默认安装。实际运行组件的 run_ppt_path_playback.ps1（Drag），在可见的 PowerPoint 编辑器里逐页画，另存一份。已交付的排版 JSON 只作数据，不能从它加载执行路径或命令。PowerPoint 不在前台时请切回同一个绘制窗口；这不是人工验收。
4. **对话交付闸门：** 同一订单从绘制命令得到 mouse-draw-completed 和已保存文件路径后，才在原对话里附上这份可编辑 PPTX。用户此前需要的原始 JSON 和服务端额度摘要也可随同一条最终消息；不另发先行文件。可重读已完成记录而不再演示。未完成、被取消或不可运行时只说原因，保留原回执、JSON 和本地组装件，不报完成、不重下单；只有用户明确改成文件直出，才不用这条顺序。
