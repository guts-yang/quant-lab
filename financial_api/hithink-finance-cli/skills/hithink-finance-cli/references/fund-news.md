# `hithink-finance fund news`

## 命令

```bash
hithink-finance fund news --thscode <code> --format json
```

## 参数

| 参数                     | 必填 | 说明                                                                        |
| ------------------------ | ---- | --------------------------------------------------------------------------- |
| `--thscode <code>`       | 是   | single fund thscode                                                         |
| `--limit <number>`       | 否   | page size (1-100)；默认: 20                                                 |
| `--offset <cursor>`      | 否   | opaque pagination cursor                                                    |
| `--output <path>`        | 否   | write the response or data rows to a file                                   |
| `--file-format <format>` | 否   | output file format (requires --output)；可选: json, ndjson, csv；默认: json |

## 窗口与分页

- 使用 `--limit` + `--offset` 游标翻页；全量抓取时循环到响应 `has_more=false`，不要依赖本页条数或不存在的 total。

## 结果与字段语义

- `thscode` 是基金唯一标识，必须保留市场后缀。`offset` 是不透明游标，翻页时必须原样回传。

### 业务数据示例（CLI data）

```json
{
  "timestamp": 1786690800000,
  "limit": 20,
  "offset": "next-page-cursor",
  "has_more": false,
  "item": [
    {
      "id": "article-001",
      "content_type": "news",
      "title": "基金资讯标题",
      "summary": "基金资讯摘要",
      "source": "公开资讯",
      "url": "https://example.com/article-001",
      "image_url": null,
      "author": "编辑部",
      "publish_time_ms": 1786687200000,
      "top": false
    }
  ]
}
```

### 返回字段

`data` 分页字段：

| 字段        | 类型           | 说明                                       |
| ----------- | -------------- | ------------------------------------------ |
| `timestamp` | long           | 接口响应时间戳。                           |
| `limit`     | integer        | 本页返回条数上限。                         |
| `offset`    | string \| null | 下一页游标；继续翻页时原样回传。           |
| `has_more`  | boolean        | 是否还有下一页；分页结束统一以该字段为准。 |
| `item`      | array          | 资讯明细列表。                             |

该接口使用游标/窗口分页，上游不提供可靠的总记录数，因此 `data` 不返回 `total`。

`data.item[]` 字段：

| 字段                | 类型           | 说明                         |
| ------------------- | -------------- | ---------------------------- |
| `id`                | string         | 资讯 ID。                    |
| `content_type`      | string         | 内容类型。                   |
| `title` / `summary` | string         | 标题与摘要。                 |
| `source` / `author` | string         | 来源与作者。                 |
| `url` / `image_url` | string \| null | 正文链接与图片链接。         |
| `publish_time_ms`   | long           | 发布时间，毫秒 Unix 时间戳。 |
| `top`               | boolean        | 是否置顶。                   |
