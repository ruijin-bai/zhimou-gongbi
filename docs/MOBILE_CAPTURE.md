# 智眸·工笔手机采集端

## 入口与定位

- 开发入口：`http://<电脑局域网IP>:<开发前端端口>/mobile/`
- 生产入口：与网页端同域部署后的 `/mobile/`
- 技术形态：独立手机界面 + PWA；与网页端共用 FastAPI、账号、项目、分部分项和影像库。

## 第一版闭环

1. 平台账号登录并加载本人可访问项目。
2. 与网页端使用同一棵清单树，按单项/单位工程 → 分部工程 → 分项工程 → 检验批逐级定位；只有最终填报节点可确认。
3. 调用后置相机或从相册批量选择照片/短视频。
4. 记录采集时间、现场备注和 GPS 经纬度。
5. 在线时上传到现有影像库；断网或传输中断时存入 IndexedDB 待传队列。
6. 恢复联网后按采集顺序自动续传，并可查看本人最近 20 条上传记录。

## 数据契约

`POST /api/v1/images/upload` 在原字段基础上支持以下可选 multipart 字段：

- `capture_time`：ISO 8601 拍摄时间；手机显式采集时间优先于文件 EXIF。
- `remark`：现场备注，最多 2000 字。
- `latitude` / `longitude`：必须成对出现，写入 `exif_data.mobile_location`。
- `location_accuracy`：浏览器返回的定位精度，单位为米。

不新增数据表；GPS 作为影像来源元数据保存在既有 `site_images.exif_data` 中。

## 本地运行

```powershell
# 后端（项目 venv）
cd zhimou_gongbi\backend
.\venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001

# 前端（允许同一局域网手机访问）
cd zhimou_gongbi\frontend
npm run dev -- --host 0.0.0.0
```

手机与电脑连接同一局域网后，打开 `http://<电脑IPv4>:3000/mobile/`。

## HTTPS 要求

普通 HTTP 局域网地址可验证登录、项目树、相机/相册、在线上传和 IndexedDB 待传队列。以下浏览器能力要求可信 HTTPS（`localhost` 例外）：

- GPS 定位授权；
- Service Worker 离线壳；
- 稳定的“添加到主屏幕”安装提示。

正式试点应由 Nginx/网关以 HTTPS 同域代理前端和 `/api/v1`。


开发端口与独立数据库见[协作指南](collaboration/README.md)。HTTPS、真机相机及现场弱网需另做实际验收，不能仅凭桌面浏览器回执标完成。
