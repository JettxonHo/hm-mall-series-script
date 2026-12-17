# HM MALL 系列视频脚本与故事板

把企业填写的一份 Excel 交给 Codex，按系列制作一条 200 秒商品详情页视频的脚本、Storyboard 和所需资产图，供团队核对和品牌审批。商品和服务都可以使用，默认采用香港繁体画面说明和粤语旁白。

**[下载完整 Skill v0.3.0（ZIP）](https://github.com/JettxonHo/hm-mall-series-script/releases/download/v0.3.0/hm-mall-series-script.zip)**　[只下载通用空白 Excel](https://raw.githubusercontent.com/JettxonHo/hm-mall-series-script/v0.3.0/skills/hm-mall-series-script/assets/HM%20MALL%20商品系列資料表.xlsx)　[查看版本记录](https://github.com/JettxonHo/hm-mall-series-script/releases)

## 安装

**通过 GitHub 安装**　把下面这句话发给可以访问 GitHub 的 Codex。

```text
请用 $skill-installer 从 https://github.com/JettxonHo/hm-mall-series-script/tree/v0.3.0/skills/hm-mall-series-script 安装 Skill。已有同名版本时，先保留原版和自定义内容。检查运行依赖，并把通用空白 Excel 复制到当前项目目录，保留已有文件。
```

**通过 ZIP 安装**　解压上方下载包，用 Codex 打开含 `SKILL.md` 的 `hm-mall-series-script` 文件夹。按 `00-先读我.txt` 操作。也可以手动将该文件夹完整放到用户主目录的 `.codex/skills/` 下。已有同名版本时，先将原版备份到技能目录外。安装后在新对话中输入 `$hm-mall-series-script`，若未显示，重新启动 Codex。

## 从一份 Excel 开始

1. 将 [通用表](skills/hm-mall-series-script/assets/HM%20MALL%20商品系列資料表.xlsx) 复制到独立的项目目录，发给企业填写「系列資料」「選購理由」「款式清單」。每个系列交回一份。旧项目也支持[瓷器表](skills/hm-mall-series-script/assets/HM%20MALL%20瓷器系列資料表.xlsx)。
2. 写清适用款式、购买需求、事实依据和素材授权。设计理念、创作人、生产过程等可直接填入表内。没有货号的服务可按方案或版本界定范围。
3. 在项目目录发起新对话，附上回表和已获准使用的资料。可以直接使用下面的指令。

```text
使用 $hm-mall-series-script，根据这份 Excel 制作一条 200 秒系列视频脚本。沿用已选讲法，没选时先推荐并询问。核实商品资料与同类产品，标出每 30 秒的知识点，交付图文脚本、逐镜故事板、适用角色资产、手机 PNG 和内部制作资料。列出需要补证的事项，另行整理品牌送审预览。
```

多个企业同时交表时，按企业及系列分开处理。若一份回表需要分片，请写明每条片的范围。已有脚本修订时，提供原稿并指出镜号或修改目标。

## 脚本与核对

| 时间 | 观众要知道什么 |
| --- | --- |
| 00:00–01:00 | 从哪里来，用什么做，经过什么工序或服务步骤？ |
| 01:00–02:20 | 哪个细节在实际使用中带来什么好处？ |
| 02:20–03:20 | 在相同条件下，与同类真实产品相比，哪种需求下更适合选它？ |

可选生活剧情、人物讲解、商品演示、工艺纪录、开箱选配、对比评测，也可指定其他讲法。所有讲法共用[内容与 infoAI 验收规则](skills/hm-mall-series-script/references/infoai.md)。每 30 秒至少一个有依据的知识点，最后 20 秒也要覆盖，全片至少 7 个不同知识点。审阅稿标明镜号、时码、讲解、画面和来源，配音只读台词。

## 交给谁看

| 使用者 | 对应材料 |
| --- | --- |
| 内部审稿人 | 可编辑 Word、交互脚本、可视化故事板和手机 PNG。按镜号核对产品、人物、知识点和旁白。 |
| 品牌方 | 团队核实事实、素材权限和可外发范围后，单独提交同一版本的完整脚本、Storyboard 和适用资产图。资料不足时保留内部核对稿。 |
| 制作团队 | 品牌方明确批准当前版本的三项材料后，团队才可使用提示词、参考图和旁白在灵画等平台制作。修改后重新编号并送审。 |

内部九项资料包括营销分析、完整脚本、逐镜分镜表、图片提示词、视频提示词、配音文稿、素材需求清单、`storyboard.json` 和自动质量审核报告。内部包和企业原表不随品牌送审稿外发。

## 运行条件

- 在能读取本地文件并运行 Python 的 Codex 环境中使用。Python 3.10 或以上，依赖见 [requirements.txt](skills/hm-mall-series-script/scripts/requirements.txt)。可在独立虚拟环境中运行 `python -m pip install -r scripts/requirements.txt`，工作目录选含 `SKILL.md` 的文件夹。
- Codex 负责研究、选题和写作，Python 负责读表、检查和导出。核查公开竞品需要能访问相应资料。人物主图和情境图需要可用的图像生成工具或合规的现有素材。商品外观以获准的真实参考图为准。
- 导出手机 PNG 时，另需 Node.js、Playwright 与 Chromium 或 Chrome。可在项目目录运行 `npm install playwright`，缺少浏览器时再运行 `npx playwright install chromium`。在同一项目目录启动导出，或用 `PLAYWRIGHT_MODULE` 指向本地 Playwright 模块。
- 具体用法见[脚本交付说明](skills/hm-mall-series-script/references/handoff.md)和[故事板导出说明](skills/hm-mall-series-script/references/visual-board.md#导出)。工具不会自动发送审批、配音、制作或发布视频。200 秒为规划时长，仍需试读。

## 资料保护与版本

公开包只含 Skill、规则、运行程序、说明和两份空白模板。请在仓库外保存回表、授权原图和生成结果。发送图片前检查定位、作者等元数据。不要把企业资料上传到公开仓库或 Issues。

- **v0.3.0**　增加逐镜故事板、角色图关联、手机 PNG、品牌送审预览、全行业知识点及依据检查。通用表的查重覆盖全部 200 个预留行。旧回表可以沿用，旧脚本须补全知识点和依据后重导。
- **v0.1.0**　首个公开版本，提供企业空白表、批量读表和九项脚本资料。
