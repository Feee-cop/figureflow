# PPT Master 原始回执（兼容原 V1 API）

workflow 在第一次打包时自动附上已完成确认的 confirm_ui 五件及 pptmaster-order-contract.json。旧 ZIP 可照旧发送；同单重试继续使用原 ZIP 和订单回执，不重打包或覆盖。

没有回执的订单保持原来接口兼容性；这不代表人工作业核验通过，也不代表授权跳过确认。回执须使用最终已绑定的清单原字节；点击过的确认不需要重做。指纹只检查原件之间一致，不证明签发者身份。

运营者在本机执行 python figureflow.py worker receipts JOB RECEIPTS.zip 取回上下单绑定的原件，即使订单成品交付后输入包被清除也可以取回。无公开回执下载接口。仅留原始小 JSON，不在日志中显示正文或密钥。
