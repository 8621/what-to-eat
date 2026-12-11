# 今天吃什么

一个帮你决定下一餐的移动端 Web 工具。看看附近有哪些餐馆，按口味缩小范围，再随机选一家。

[在线体验](https://eat.wenyeji.com/)

## 移动端预览

<img src="docs/preview-home.png" alt="今天吃什么线上首页，使用深圳市民中心的公开示例位置" width="390">

截图使用线上站点的公共地标示例。仓库版的推荐文案已更新。

## 核心功能

- **找附近餐馆** · 使用腾讯位置服务 LBS 检索 1 公里或 3 公里内的餐馆，支持按菜系、口味和可用的人均价格筛选。
- **随机推荐** · 从候选餐馆里获得用餐推荐，查看距离和地址。偶尔也会给出一个用餐灵感。
- **地图导航** · 在推荐详情中一键打开高德地图或百度地图。

## 本地运行

需要 Python 3.10 或更新版本。

```bash
git clone https://github.com/8621/what-to-eat.git
cd what-to-eat
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

在 [腾讯位置服务控制台](https://lbs.qq.com/dev/console/home) 创建有地点搜索权限的 WebService API Key，在本地 `.env` 中填写 `TENCENT_MAP_KEY`，或通过部署环境设置同名变量。环境变量优先于文件。密钥由后端读取，请将 `.env` 保留在本地。

```bash
python app.py
```

打开 `http://127.0.0.1:8105/`。手机远程访问时用 HTTPS，以便浏览器请求定位权限。也可以选择「使用示例位置」，用深圳市民中心体验检索。点击「定位附近」后，浏览器会请求定位权限。检索会将保留三位小数的坐标交给腾讯位置服务，结果缓存在进程内存中。

## 接下来

- 改善人均价格区间筛选，区分已知价格与暂无报价的餐馆。
- 优化推荐动效，缩短等待时间，让低动效模式也能顺畅使用。

欢迎提交 [Issues](https://github.com/8621/what-to-eat/issues) 分享建议或复现步骤，也欢迎提交 [PR](https://github.com/8621/what-to-eat/pulls)。

项目采用 MIT 许可，详见 [LICENSE](LICENSE)。
