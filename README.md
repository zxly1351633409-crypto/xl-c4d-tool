# XL C4D Tool 3.5.130

适用于 Windows x64。主要测试环境为 Blender 5.3.1。

[下载 3.5.130 安装包](https://github.com/zxly1351633409-crypto/xl-c4d-tool/releases/download/v3.5.130/xl_c4d_tool-3.5.130.zip) · [上一版 3.5.129](https://github.com/zxly1351633409-crypto/xl-c4d-tool/releases/tag/v3.5.129) · [69 项双入口与第二轮优化](docs/3.5.125/README.md) · [Cycles 材质及实测范围](addons/xl_oc_masks/README.md)

## 3.5.130 · 散布实例着色与砖瓦修正

- 在着色器编辑器「c4d小工具 → XL · Cycles 材质」加入实例范围、实例随机、实例颜色和实例图像坐标。可用点位编号稳定分色，并区分透明黑与未填写的颜色。
- 砖瓦图案修正六角色号、鱼鳞接缝和三角缝宽。重新放置时使用新版，已有工程保留原组和接线。
- 两款原破碎与独立破碎 2.0、保形网格重构和散布仍可使用。原有污渍和衰减按钮保持不变。

[操作示例与对照数据](docs/3.5.130/README.md) · [散布 CSV 样例](docs/3.5.129/scatter.csv)

## 3.5.129 · 破碎 2.0、保形网格重构与散布

- **破碎 2.0** 位于 3D 视口 N 面板的「修改器 → 建模」，紧跟原「破碎」按钮。生成独立碎块，可重建或还原源对象。「精确破碎」「破碎」及其几何节点入口保留，已有工程不会自动迁移。
- **保形网格重构** 位于「四边重网格」旁。根据拓扑选择规则环带、双壁弯管、保形接头、配对曲面或开放平面。结果另建对象，遇到无法安全保留的数据会取消。面数受几何与属性约束，近似模式可能产生 UV 偏移。
- **散布** 沿用六个入口。随机分布和完整系统增加目标数量、连续朝向和遮罩控制。完整系统支持冻结、恢复实时分布，以及带可选实例编号和线性 RGBA 的本地矩阵 CSV。

[操作示例与限制](docs/3.5.129/README.md) · [散布 CSV 样例](docs/3.5.129/scatter.csv)

## 3.5.128 · 原有材质按钮

在着色器编辑器按 N，打开「c4d小工具 → c4d_材质节点助手 → OC_纹理效果」，点击原来的「污渍」或「衰减」。两个按钮直接放置 r17 污渍和 r18 衰减，其他位置不再重复显示这两个按钮。原工程里的节点和连线保持不变。

## 3.5.127 · 衰减

在着色器编辑器的 N 面板进入「c4d小工具 → c4d_材质节点助手 → OC_纹理效果 → 衰减」。可以直接选择视角、方向 90° 或方向 180°。新版修正了方向模式的背面与零向量，减少掠射角的异常亮暗。可连接与着色器共用的法线。旧工程保留原组，新放置的节点使用新版。

[单独下载衰减](addons/xl_oc_masks/XL_Falloff_18.blend) · [参数、性能和误差](addons/xl_oc_masks/README.md)

## 3.5.126 材质更新

污渍新增可选的「颗粒混色」输出。需要细颗粒时，将它接到混色节点的系数。制作遮罩、凹凸或粗糙度时，仍可使用「污渍」。已保存的节点组不会被替换。单独取用新版污渍可直接下载 [XL_Dirt_17.blend](addons/xl_oc_masks/XL_Dirt_17.blend)。[原生节点说明和实测](addons/xl_oc_masks/README.md)

## 安装

下载本页的 3.5.130 安装包，在 Blender 的「编辑 → 偏好设置 → 插件 → 从磁盘安装」选择 `xl_c4d_tool-3.5.130.zip` 并启用。安装包内含主插件、节点库，以及 13 个中文 Cycles 材质入口。GitHub 自动生成的 Source code 压缩包用于查看源码。

已有日常测试构建 3.5.135 的用户请先保留原版。这次沿用公开发布序号，包含该构建的 69 项节点库与第二轮优化。涉及第三方授权的商业材质预设和 Claymate 资源未纳入公开包。旧工程继续保留已有节点组，建议另存副本后再添加新版节点。

## 常用入口

| 位置 | 操作 |
|---|---|
| 3D 视口 → N → c4d小工具 → 修改器 → 生成 | 直接点击网格或样条，在游标处新建参数体。选中轮廓后可使用挤压、扫描、旋转和放样。 |
| 修改器栈 | 点击名称切换当前层，蓝色标明当前项。 |
| 几何节点编辑器 → N → c4d小工具 | 在画布放置节点。Esc 或右键取消后恢复物体和节点的原选择。 |
| 散布 | 查看密度来源、实例源和渲染状态，区分预览与最终渲染。 |
| 着色器编辑器 → N → c4d小工具 → c4d_材质节点助手 → OC_纹理效果 | 原来的污渍和衰减按钮直接放置新版节点组。 |
| 着色器编辑器 → N → c4d小工具 → XL · Cycles 材质 | 放置曲率、三平面映射、C4D 噪波、木纹、砖瓦图案、大理石或投影坐标。 |

本版目录有 118 项。双入口回归覆盖其中原定的 69 项，包括 22 个可直接新建的参数体。逐项输入与历史输出见[验收表](docs/3.5.125/matrix.csv)。Cycles 材质为原生节点近似实现，渲染时无需 Octane。

## 从源码打包

使用 Python 3.11 或更新版本在仓库根目录运行 `python scripts/build_release.py`。脚本按 `scripts/release_files.json` 核验文件与 SHA-256，在 dist 中生成主安装包。材质组另有[独立重建脚本](addons/xl_oc_masks/rebuild.py)。

## 设计参考与第三方组件

本项目借鉴、集成或研究了如下项目。详细来源与许可见 `xl_c4d_tool/THIRD_PARTY_LICENSES.md`。

### 组件与历史参考

| 项目 | 作者 | 许可 | 用途 |
|---|---|---|---|
| Node Preview v1.21 | Simon Wendsche (B.Y.O.B.) | GPL-3.0 | 节点缩略图预览 |
| Node Arrange v1.12.1 | Leonardo Pike-Excell | GPL-2.0 / 3.0 | 节点自动排列 |
| NetworkX 3.4.2 | NetworkX Developers | BSD-3-Clause | Sugiyama 算法依赖 |
| QRemeshify 1.1.0 | ksami (QuadWild/QuadPatches) | GPL-3.0 | 四边重拓扑 |
| B4D Tools 1.5.0 | Manellopgar | GPL-2.0 | 克隆器/效果器/域基础语义 |
| Cashew Nodes | Con11 | GPL-3.0 | 破碎/置换/浮雕研究基础 |
| CGMatter Nodes 6.0.0 | CGMatter | GPL-2.0 / 3.0 | 精确破碎等依赖 |
| Physical Starlight 1.8.3 | Physical Addons | GPL-3.0 | 历史参考，发布包未附带物理天空 |
| SuperLoft | — | — | 放样核心依赖 |

### 研究后独立实现

| 参考项目 | 研究范围 | XL 实现方式 |
|---|---|---|
| Advanced Array Tool 2.6.1 | 克隆随机变换/权重 | 原生节点独立实现 |
| Geo-Scatter 5.6.3 | 分布/遮罩/LOD/代理 | 原生节点独立实现 |
| Conform Object 1.6 | 投射/偏移语义 | 独立 GN 路线 |
| Cinema 4D / Maxon | 产品行为/参数语义 | 作为行为规格，不复制源码或商标 |

Cinema 4D、Blender、Octane 及相关名称属于各自权利人。项目独立开发，与上述品牌无官方隶属或背书关系。

## 许可证

本仓库按 [GNU GPL v3](LICENSE) 发布。随附第三方组件仍保留各自版权声明和许可证。贡献代码必须与 GPL-3.0 兼容。

## 支持作者

如果这个工具帮到你，欢迎请作者喝杯奶茶。所有支持均为自愿，不影响插件功能、更新或开源许可。

<img src="docs/assets/wechat-donation.jpg" alt="微信赞赏码" width="360">

## 文档

- [版本记录](xl_c4d_tool/CHANGELOG.md)
- [开发与资产审计](xl_c4d_tool/DEVELOPMENT_LOG.md)
- [第三方许可与公开边界](xl_c4d_tool/THIRD_PARTY_LICENSES.md)
- [贡献指南](CONTRIBUTING.md)
- [安全策略](SECURITY.md)
