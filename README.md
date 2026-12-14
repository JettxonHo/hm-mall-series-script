# HM MALL 系列视频脚本

企业填一份 Excel，制作人用 Codex 把它整理成一条 **200 秒的商品详情页脚本**。同一系列的款式共用一条脚本，个别款式的特色只在对应镜头里介绍。

**[下载 v0.1.0 微信分享包 ZIP](https://github.com/JettxonHo/hm-mall-series-script/releases/download/v0.1.0/hm-mall-series-script.zip)**　·　[只下载企业空白表](https://raw.githubusercontent.com/JettxonHo/hm-mall-series-script/v0.1.0/skills/hm-mall-series-script/assets/HM%20MALL%20商品系列資料表.xlsx)　·　[查看所有版本](https://github.com/JettxonHo/hm-mall-series-script/releases)

## 第一次使用

**1. 安装到电脑上的 Codex。** 收到微信 ZIP 后请解压，打开里面的 `00-先读我.txt`。如果能直接访问 GitHub，也可以把下面这句话发给 Codex，二选一即可。

```text
请用 $skill-installer 从 https://github.com/JettxonHo/hm-mall-series-script/tree/v0.1.0/skills/hm-mall-series-script 安装这个 Skill，检查 Python 依赖，并把通用空白 Excel 复制到当前工作文件夹。已有同名文件请保留。
```

**2. 让企业填表。** 每个系列复制一份「HM MALL 商品系列資料表.xlsx」。填写「系列資料」「選購理由」「款式清單」，写出买家要解决的问题。创作理念、专利工艺、服务流程等内容可以写进补充区，注明适用款和是否必须介绍。企业无须写分镜或寻找竞品。已有瓷器旧表的团队也可以继续使用。

**3. 把填好的表放到工作文件夹，在 Codex 新对话里发送下面这句话。**

```text
使用 $hm-mall-series-script，根据这份 Excel 制作 200 秒系列视频脚本。按适用款安排企业必讲内容，查证可比产品，交付微信 Word、交互网页和九项制作资料。列明需要补充或人工确认的内容。
```

默认用香港繁体写画面说明，配粤语旁白。需要普通话时，在指令末尾加上「请用简体中文和普通话旁白」。

## 脚本怎么安排

| 片段 | 回答买家的问题 |
| --- | --- |
| 0–60 秒 · 产品溯源 | 它从哪来，为什么这样设计或制作？ |
| 60–140 秒 · 产品优点 | 哪个细节在实际使用中能帮到我？ |
| 140–200 秒 · 对比优势 | 和同用途的真实产品相比，什么条件下更适合我？ |

例如两位设计师分别负责不同款式，就按款式交代署名、创作原因和看得见的设计细节。换成线上服务，可以讲需求的由来、使用步骤和不同方案的实际区别。资料不足时先给出补充清单，不虚构事实或强行凑满时长。

## 收到的结果

- **微信审稿**　打开可编辑 Word 分镜。有可用且获准的产品图时配图，缺图时交文字审阅稿和素材清单。
- **制作交接**　解压生成的脚本包，打开 `index.html` 浏览分镜、核对引用、复制提示词和旁白，再由制作人交给灵画等工具。
- **九项资料**　产品营销分析、完整脚本、逐镜分镜表、图片提示词、视频提示词、旁白文稿、素材需求清单、`storyboard.json` 和自动质量审核报告。

## 运行条件和资料保护

使用能读取本地文件、运行 Python 并查阅公开来源的 Codex 环境。研究与写稿由 Codex 完成，附带脚本负责读表、检查及导出。需要 Python 3.10 或更高版本，依赖见 [requirements.txt](skills/hm-mall-series-script/scripts/requirements.txt)。如果当前环境缺包，可以让 Codex 在工作文件夹内创建独立虚拟环境安装。

安装后若未出现技能，请重启 Codex，输入 `$hm-mall-series-script` 检查。手动安装可把含 `SKILL.md` 的整个 `hm-mall-series-script` 文件夹放入用户主目录的 `.agents/skills/`。详见 [OpenAI 的 Skill 使用说明](https://developers.openai.com/codex/skills/)。

本仓库仅提供工具和空白模板。请在获准的工作环境里处理企业资料，勿将填好的表、原图或客户信息提交到公开仓库或 Issues。200 秒是脚本规划时长，制作前仍需核对事实、图片授权、比较条件和旁白试读。这里的流程到脚本交付为止，不会自动生成或发布视频。
