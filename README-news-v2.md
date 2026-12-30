# Shuying 新版资讯模块（测试分支）
 
目前仅预览，不调用 Buffer 或 X 写入接口；原有 main 分支与 Xiaoyu 仓库不变。
 
- 美东 America/New_York 08:00–24:00，自动适应夏令时；每日计划 8–12 个时点，默认 10。无新内容则跳过。
- 英文中帖 50%、短帖 40%、长帖 10%，自然表达，不规定固定字数。
- 独立新闻研究：GDELT DOC API，以英文标题及来源识别候选事件；标题相似和不同域名只作为初筛，不能替代事实核验。保留原始链接和数据来源署名。
- X 热榜选题仅作为待人工审阅的草稿；不以自动化发布 X 热榜。
- GLM 4.7 Flash 提供英文草稿，FLUX.1 schnell 提供标注为 AI illustration 的原创概念插画；不伪造实拍新闻。
 
## 配置下一步
为 Shuying 使用独立的 Cloudflare Workers Free 账户，不开通付费计划或预付费额度。
在 **Shuying** 仓库的 Settings → Secrets and variables → Actions 中设置这两个 secret：
 
- CLOUDFLARE_ACCOUNT_ID
- CLOUDFLARE_API_TOKEN（仅授权 Workers AI 所需权限，限制为该账户）
 
凭据不得进入聊天、日志、源码或另一个仓库。不需要新的 Buffer API key。
 
## 验证
```sh
python -m pip install Pillow
python -m unittest -v test_news_v2
python news_v2.py
# 配置安全环境变量后，显式调用免费 API，只生成预览，不发帖：
python news_v2.py --live --out /tmp/shuying-preview
```
未设置凭据时不进行网络生成。服务错误时不自动切换付费服务。免费 10,000 Neurons／UTC 日。上线前仍需验证实际账户额度、实时新闻来源可用性、生图结果、可靠持久化与 Buffer 发布保护。预览不是生产发布器。
 
参考：
- https://developers.cloudflare.com/workers-ai/platform/pricing/
- https://developers.cloudflare.com/workers-ai/models/glm-4.7-flash/
- https://developers.cloudflare.com/workers-ai/models/flux-1-schnell/
- https://www.gdeltproject.org/
- https://help.x.com/en/rules-and-policies/x-automation
- https://help.x.com/en/using-x/original-content-rewards
