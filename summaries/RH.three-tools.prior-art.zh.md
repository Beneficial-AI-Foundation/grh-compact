# 黎曼猜想路线中三种方法的首创性

**公开文献查新　·　2026 年 12 月 28 日**　　核对对象为《黎曼猜想证明路线中的三种数学工具》及其技术来源。蓝色文献名可在 PDF 中点击。

## 结论与范围

**最有根据的首创性主张，是用 theta 提升链的长度实现数域上的重数放大。** 共同扭曲已有很接近的先例。Frobenius 配对消去的创新候选集中在有明确代价上界的多组换基引理。三项都能追溯到中文导读之前的公开材料。

| 方法 | 已有先例 | 本次未找到更早同等结果的部分 |
|:---|:---|:---|
| 提升链 | 高重数、平方根选参、复合 theta 对应 | 在数域素数和中，逐层重复同一余项并以整链体积控制损失 |
| 共同扭曲 | 同一特征全部幂的非消失、控制单项估值、压低 Selmer 长度 | 容许各检验起点不同，以同一个扭曲的各幂同时满足分项估值和 Selmer 长度界 |
| 配对消去 | 估值环消元、超奇异 CM 曲线的整除界 | 同位置同列高共享方向，按两端代价取小，并导出矩阵子式微分的整除界 |

## 以何时公开为准

按[滑铁卢大学 Michael Rubinstein 的版本记录](https://math.uwaterloo.ca/~mrubinst/alpoge_claude_grh/)，Alpöge 于 2026 年 11 月 20 日发布原版，Luke Sernau 与同事及 Claude 于 11 月 25 日发布[短版](https://github.com/lsernau/grh-lean)。本报告以前一个日期为主要界线，分开记录短版才核实到的细节。初始本地提交 `1c79b9a` 已有下面对应的四个源文件。

[Alpöge 的自述第 1 页](https://alpo.ge/remark.pdf)直接交代了第一项的构思和链长建议。第二、三项的具体命题可在短版查到。尚无充分证据把这两项逐条归给个人，也不能把短版的每一步都倒推到原版。中文导读可以有自己的解释、例子和推导，方法的优先权需另计。

## 如何判断与复查

检索公开网页、arXiv 题录及全文、Math-Net、Numdam、作者主页和项目源码，沿源码的相关文献及论文引用反查。核心检索词列于各页。优先比较对象、量词顺序、参数依赖和结论强度。后出讲义用于定位，不充当前例。未全面覆盖 MathSciNet、zbMATH、付费全文和未公开手稿。未检出同等结果只能支持有范围的优先性判断。本次不审定 RH 证明的正确性。

# 01　用 theta 提升链模拟重数

**判断　·　具体用途有较强的首创性证据。** 建议把主张限定在用不断增长的自守提升链放大同一个数域素数余项，并通过同一条链的算术体积比较控制总代价。

## 沿三条文献线索回溯

1. **重数和平方根选参。** [Stepanov（1969），§3，式 (24)–(25)](https://www.mathnet.ru/php/getFT.phtml?jrnid=im&option_lang=eng&paperid=2197&what=fullteng) 已在有限素域上构造有重根的辅助多项式。固定曲线次数时，用平方根量级的重数平衡相反方向的代价。[Bombieri，Bourbaki 报告 430](https://www.numdam.org/article/SB_1972-1973__15__234_0.pdf) 说明了曲线上高阶消失的作用。这两点不能列为本路线首创。
2. **复合 theta 对应。** [Hongyu He（2002），§7.3](https://arxiv.org/pdf/math/0210370#page=26) 已定义多步局部 theta 对应的复合，研究酉表示。[Gan–Qiu–Takeda](https://arxiv.org/abs/1207.4709) 研究全局提升的 Rallis 内积公式。两者分别提供复合与内积比较的前例，未找到把链长用作素数和重数的步骤。
3. **大小与整除比较。** [Pritsker 对 Gelfond–Schnirelman 方法的研究](https://arxiv.org/abs/1307.5361)用小范数整系数多项式研究素数计数。[Bost，命题 4.5–4.6 及后续应用](https://numdam.org/item/10.1007/s10240-001-8191-3.pdf#page=39) 用过滤、各阶取值映射和高度控制算术代价。这些为体积比较提供前史。

## 哪一步有区别

短版 [Main.lean 中的 star_inequality](https://raw.githubusercontent.com/lsernau/grh-lean/main/grh-compact/src/New/Main.lean) 把 $m$ 放在同一个余项前面。中文核心稿的归约目标为

$$
m\,\mathrm{rem}\le fa(\log b)^5,\qquad
R_M(x)\le \frac{\varphi(M)(\log b)^6}{m}+x^{-10^6}.
$$

若每层各付一次完整损失，除以 $m$ 就会失去收益。应查新的关键正是让同一余项累加，而使余下代价在所取尺度上可控。[Alpöge](https://alpo.ge/remark.pdf) 把为长度 $X$ 的 von Mangoldt 和选约 $\sqrt X$ 次提升的建议归给 Claude，不能据此把整套方法归给单方。

[Askianakis（2026 年 12 月），第 8 页 G31](https://arxiv.org/pdf/2612.00887#page=8) 也将这一步列为可追溯到组成技术、尚未从前例完整重建的操作。其研究对象是原版。[Banks §2.2](https://arxiv.org/html/2612.09198v1#S2.SS2) 可对照两种重数的含义。

**检索词**　`Stepanov`、`chain of theta lifts`、`quantum induction`、`von Mangoldt`、`multiplicity`、`filtered evaluation maps`。

# 02　用一个扭曲同时控制各层

**判断　·　“同一特征的所有幂同时非消失”有明确先例。** 较强的候选是多项式次数不受限时的统一精度，以及把这种精度同时用于两类算术量。

## 最接近的旧结果

[Fischer–Nordentoft，2026 年 6 月 30 日首版，定理 3.2](https://arxiv.org/pdf/2606.31646v1#page=17) 考虑指数有界的水平交换 pro-$p$ 群、赋值离散的完备系数环和满足 $\nu(1)\ne0$ 的测度。存在有限特征子群 $M_\nu$，使

$$
\forall\chi\quad \exists\chi_0\in M_\nu\quad \forall n\in\mathbb Z,
\qquad \nu((\chi\chi_0)^n)\ne0 .
$$

同文[定理 5.3](https://arxiv.org/pdf/2606.31646v1#page=26) 在中心值非零、指定辅助素数集有正密度等条件下，给出一族新形式对同一扩张所有特征的扭曲中心值非消失。循环群情形直接覆盖一个生成特征的所有幂。时间早于 11 月，不能把这一选择思想单独列为首创。前例的存在也不能证明后人曾借用它。

更早的 [Kriz–Nordentoft，命题 2.7、定理 2.8](https://arxiv.org/pdf/2310.20678v3#page=12) 已给出离散最大模原理和近最小估值的特征选择。[Hida，定理 4.3](https://www.math.ucla.edu/~hida/ELLC.pdf) 处理特定反圆分族的 Hecke 值模 $p$ 非消失。[Mazur–Rubin，命题 9.17](https://arxiv.org/pdf/1503.04642#page=23) 用辅助素数降低相对 Selmer 群长度。

## 不能直接由这些结论读出的要求

[短版单位根引理](https://raw.githubusercontent.com/lsernau/grh-lean/main/grh-compact/src/New/Selmer/RootsOfUnityPoints.lean) 容许 $F_{i,j}$ 各自在不同的近单位点 $u_{i,j}$ 取得估值上界 $B_i$。固定精度、检验数、变量数等参数后，先确定足够大的阶数上限，再对任意次数的这些整多项式寻找同一组 $p$ 幂阶单位根，使

$$
v_p(F_{i,j}(\boldsymbol\zeta^{\,j}))\le B_i+\Delta
\quad(1\le j\le m,\ \text{所有 }i).
$$

另有总次数受限的首一辅助检验。单纯非零容许任意大的有限估值。把各项相乘只能直接控制总估值，还需额外论证才能保住每项各自的预算。更关键的是，各个初值点未必来自一个共同特征。

[短版 TwistForRows](https://raw.githubusercontent.com/lsernau/grh-lean/main/grh-compact/src/New/Selmer/TwistForRows.lean) 对固定素数及嵌入，用同一反圆分扭曲的前 $m$ 个幂控制指定模幂下的 Selmer 长度和分歧处 Hecke 值比的估值。这里的共同性限于该嵌入。引理的陈述与中文稿相近，具体证明写法的优先权另需考证。

**检索词**　`non-vanishing orbits of characters`、`all powers`、`horizontal p-adic L-functions`、`Selmer twists`、`Gauss norm`、`roots of unity`。

# 03　同时消去 Frobenius 配对

**判断　·　基础消元已有，具体的多组代价估计有创新可能。** 这一判断比第一项保守，特别是早期两变量整除文献未全部取得原文。

## 已能定位的前例

- [估值环和初等因子的代数背景](https://stacks.math.columbia.edu/tag/0ASL)解释了整系数换基。在当前格中选择泛函值估值最小的主元，再把其余基向量消成零，只需用到估值环中任意两元素的整除可比性。导读的三维例子只展示了这一步。
- [Katz（1981），Divisibilities, congruences, and Cartier duality](https://web.math.princeton.edu/~nmk/old/divcongCartier.pdf) 已研究超奇异 CM 椭圆曲线的 Bernoulli–Hurwitz 数及不变微分算子的整除性。另见 [Bannai–Kobayashi 的再证明，§5](https://arxiv.org/pdf/0804.4338#page=21)。
- [Bannai–Kobayashi（2006 年首版），定理 4.1](https://arxiv.org/pdf/math/0610163v1#page=48) 陈述超奇异 theta 系数的分母界，并明说证明留待后文。其参考文献列出 Y. Fujiwara（1988），东京大学理学部学报 35，393–410 页的两变量前例。本次仅核到这条引述。[Bannai–Kobayashi–Yasuda（2017）](https://doi.org/10.1007/s00209-016-1783-x) 的发表摘要还给出惰性素数处 Hecke 临界值整除的应用。

## 应独立比较的定量命题

[短版 JetDivisibility](https://raw.githubusercontent.com/lsernau/grh-lean/main/grh-compact/src/New/Curve/JetDivisibility.lean) 的 `exists_null_coupling_frames` 与 `norm_schurJet_le` 对应[《核心创新》第 4 节](RH.main-innovation.zh.tex)的换基构造。每个位置和列高共用一组方向，令指定的非豁免配对在相应理想下消失，同时控制

$$
\sum_{\tau,h} k_{\tau,h}\,v_p(\det M_{\tau,h})\le \eta C.
$$

$k_{\tau,h}$ 计这些列的重复次数，$\eta$ 是局部尺度的估值，$C$ 汇总不同类型的配对代价。高度一的简化情形中，两端分别需 $p^e$ 次及一次微分，代价取 $\min(j/p^e,\widetilde j)$，留下 $(j/p^e-\widetilde j)_+$。完整论证还须保持旧条件、处理高列、控制阶乘数位损失，再把估值传至子式微分。[Banks §6.2，式 (6.3)](https://arxiv.org/html/2612.09198v1#S6.SS2) 解释了这个最小值如何进入素数权重。

若更早文献只给出一两个变量的估值，尚不足以消解上述多组共享方向的创新性。反过来，这个引理也不自动给出后续 Hecke 修正算子的指数界。

**检索词**　`supersingular CM`、`Eisenstein–Kronecker divisibility`、`Frobenius pairings`、`theta jets`、`minors`、`determinant cost`。
