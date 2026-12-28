# 黎曼猜想双文稿整篇数学可信度审核

审核日期为 2026 年 12 月 27 日，仓库版本为 `5a4da65`。本次审读的[核心证明稿](../../summaries/RH.core-proof.zh.tex)、[核心创新稿](../../summaries/RH.main-innovation.zh.tex)和[审核标准](../RH_TWO_TEX_REVIEW_LOOP.md#L55-L74)均与该版本一致。

## 结论

**我对这条路线最终证明黎曼猜想有较高信心。本次整篇独立验收暂不通过。**

最有说服力的部分是从共同余体积比较到 RH 的推导。只要定理 A、B、C 对调整后的同一组数据成立，共同高度就能消去，提升链长度 $m\asymp\sqrt{x}$ 给出所需的平方根节省。单边素数误差界、二次扭曲避零窗口和 Landau 论证能够接通。

影响验收的三个问题分别涉及定理 A 的整化指数、定理 B 的全局二次矩精度、定理 C 的系数估值上界。**优先核查 A**，因为可以明确给出一族允许的参数，使未经修正的碰撞损失估计超出预算。三个问题都没有给出相应定理的反例。

### 审核范围与判据

按[缺口判据](../RH_TWO_TEX_REVIEW_LOOP.md#L55-L63)先用两稿及 Mathlib、`src/Lib` 的已证背景，判断实际假设能否支撑下游需要的结论，再核对 Lean 的陈述、归一化、常数及用法。下文引用 `src/New` 只用于定位目标和核对强度。人工关闭记录、队列状态和两稿之外的草稿均未用作证明依据。

对暂时想不到证明、推导繁复或省略中间引理的步骤，只要看不到具体障碍，就继续往下读。对仅依赖前置结论的步骤，单独说明衔接是否成立，不重复登记同一个问题。本次没有重编译全仓库，也没有逐行验证全部 Lean 证明。

| 数学环节 | 判断 | 主要依据 |
| --- | --- | --- |
| 共同参数、数域及层级 | 通过 | 可以先确定厚位置，再选窗口和层级 |
| 球面构造与厚位置数量 | 通过 | 无进位关系和严格凸性给出所需稀疏性，数量损失可吸收 |
| theta 周期与共轭归一化 | 通过 | 相对不同、标架尺度和共轭曲线面积给出一致周期 |
| A 短形式 | 暂缓 | 标记消除碰撞后，仍需控制修正算子的整化指数 |
| B 足量形式 | 暂缓 | 有限处筛核的频率界需要转为近最优的全局二次矩 |
| C 长形式 | 暂缓 | 必须找到整除程度不超过预算的实际系数 |
| A、B、C 的衔接与余体积比较 | 条件通过 | 同一族向量、同一高度和两份整化预算可接通 |
| 余项恒等式、长窗口与单边误差界 | 条件通过 | 给定主不等式，指数和选点顺序均成立 |
| 避零、Landau 论证与函数方程 | 通过 | 给定单边界后，背景定理的假设、留数符号和量词一致 |

## 一、主线为什么可信

### 共同参数可以按顺序选取

固定 $18480$ 的正倍数 $M$、素数 $d\equiv M/2-1\bmod M$ 和 $0<\varepsilon<1/100$。先取链长 $m$、秩 $r$、数域标记 $s$ 和尺度 $b$，满足

$$
\sqrt{x}\le m\le 2\sqrt{x},\qquad 2^s=m^{22},\qquad
x^5\le r\le3x^5,\qquad \log b=x^\varepsilon.
$$

令 $T$ 为模 $M$ 的 $1$ 类位置数，$H$ 为选出的厚位置数，$f=\varphi(M)T$ 为无穷处总数。球面构造给出 $T/H\le\log b$。取固定整数 $n_0>22/\varepsilon$ 后，构造损失至多为常数乘 $x^{22/n_0}(\log x)^{n_0-1}$，最终可被 $x^\varepsilon$ 吸收。

关键在于厚位置的选择不依赖 $x_1$。先固定 $X=T/H$，再取 $t=10^6\log x$，在 $[t,t^2]$ 中选择 $u$，置 $x_1=e^u$。对充分大的 $x$，仍有

$$
10^6\log x\le \log x_1,\qquad
10^6\log x_1\le\log b,\qquad
(\log x_1)^6\le\log b.
$$

随后重算整数权重和层级目标值 $U$，再选层级素数 $N$ 并构造提升链。素数存在性覆盖整个所需区间，故选点时和最终余项恒等式中的 $T/H$ 相同。

参见[核心稿的尺度调整](../../summaries/RH.core-proof.zh.tex#L385-L420)、[层级选择](../../summaries/RH.core-proof.zh.tex#L445-L478)、[创新稿的球面构造](../../summaries/RH.main-innovation.zh.tex#L4606-L4629)、[容许数据定义](../../src/New/Data/AdmissibleData.lean#L22-L48)和[背景素数定理](../../src/Lib/Analytic/Primes/AuxiliaryPrimes.lean#L69)。

### 同一余体积的两侧估计能消去共同高度

记 $D>0$ 为目标空间维数，$n$ 为选出的独立向量数，$h$ 为共同高度，$L=fa(\log b)^4$。A、B 给出

$$
n\ge(1-4/b^2)D,\qquad
V=n(h-m\,\mathrm{rem}+L),\qquad
\delta\le 5D\log(1+b^2)\,fa(\log b)^3.
$$

C 对同一族形式要求 $D(h-3L)\le V+2\delta$。这里的 $2\delta$ 来自指定嵌入与其复合共轭下的两次整化。补基对两个 Gram 行列式引入相同的换基因子，取比后消去。逐处扭曲可以不同，使用乘积公式时相乘得到的族必须逐处等于 $1$，并且高度估计使用共同因子。

令 $\ell=h-m\,\mathrm{rem}+L$。由 $|h|+m|\mathrm{rem}|\le b^2x^{99}$ 和 $D-n\le4D/b^2$，得到

$$
V=D\ell+(D-n)(-\ell)\le D\ell+4Dx^{99}.
$$

代入上下界并除以 $D$ 后，

$$
m\,\mathrm{rem}
\le 4L+4x^{99}+10\log(1+b^2)\,fa(\log b)^3
\le fa(\log b)^5.
$$

最后一步有充分余量。对充分大的 $x$，$x^{99}\le L$ 且 $\log(1+b^2)\le3\log b$，所以右边至多为 $38L$，而 $\log b\ge128$。

参见[核心稿的比较](../../summaries/RH.core-proof.zh.tex#L118-L126)、[创新稿的乘积公式](../../summaries/RH.main-innovation.zh.tex#L4375-L4394)、[逆比值汇总](../../summaries/RH.main-innovation.zh.tex#L4571-L4589)和[Lean 中上下界的陈述](../../src/New/Endgame/LongForms.lean#L63-L81)。

### 平方根节省与解析收尾

两尺度的余项恒等式为

$$
\frac{\mathrm{rem}}{aH}
=R_M(x)-R_M(x_1)+\frac TH R_1(x_1).
$$

长窗口估计对 $0\le X\le e^t$ 一致成立，选取 $X=T/H$ 后，括号中的误差 $R_M(x_1)-(T/H)R_1(x_1)$ 至多为 $e^{-t}$。由 $f/H\le\varphi(M)\log b$ 得

$$
R_M(x)\le\frac{\varphi(M)(\log b)^6}{m}+x^{-10^6}
\le\varphi(M)x^{-1/2+6\varepsilon}+x^{-10^6}
\le x^{-1/2+8\varepsilon}.
$$

这条推导无需采用核心稿中另列的带误差项素数定理。对任一候选零点 $\rho$，先取 $1/2<\beta=1/2+8\varepsilon<\min(1,\Re\rho)$，再选择同一个 $d$ 避开所有模 $M$ 特征的扭曲零点。之后才使用允许阈值依赖于 $d$ 的单边界。

在实区间 $(\beta,1)$ 上，误差变换的留数为 $n(s)/(\varphi(M)s(1-s))\ge0$，其中 $n(s)$ 表示未扭曲零点总重数。非负尾函数的变换具有相反的留数符号。若实收敛横坐标大于 $\beta$，负留数与尾积分非负矛盾，正则延拓又与 Landau 论证矛盾。因此误差变换在 $\Re s>\beta$ 全纯。候选点处没有扭曲零点抵消留数，故 $n(\rho)=0$。主特征和函数方程随即给出经典 RH。

参见[余项恒等式](../../summaries/RH.main-innovation.zh.tex#L2992-L2997)、[核心稿的解析收尾](../../summaries/RH.core-proof.zh.tex#L513-L595)、[二次扭曲避零定理](../../src/Lib/Analytic/QuadraticTwist/ZeroFreeTwist.lean#L193)和[Landau 引理](../../src/Lib/Analytic/Landau/PolarLandau.lean#L88)。

## 二、影响整篇验收的三个数学问题

### A．消除碰撞后，整化指数是否仍在预算内

固定素数 $p\equiv-1\bmod Md$。该剩余类与模数互素，故这样的素数存在。由 $d\equiv7\bmod8$ 得 $\chi_d(p)=(-1/d)=-1$。当 $x$ 充分大时，$p<x_1$ 且 $m>p+1$，所以 $p$ 是非短惰性素数，$-p$ 模 $M$ 的阶为 $1$。

在这个例子中，所有正奇指数都会发生顶部位置碰撞。[创新稿的碰撞公式](../../summaries/RH.main-innovation.zh.tex#L2800-L2819)给出

$$
C_p=\frac{Ta}{p(1-p^{-2})},\qquad
\ell_p=\frac{fa(\log b)^2}{p}.
$$

因此

$$
\frac{mC_p}{\ell_p}
=\frac{m}{\varphi(M)(1-p^{-2})(\log b)^2}
\asymp x^{1/2-2\varepsilon}\longrightarrow\infty.
$$

这证明**未修正估计中的损失项不能直接被现有预算吸收**。该计算没有给出实际估值损失的下界。

[创新稿提出的标记与 Hecke 修正](../../summaries/RH.main-innovation.zh.tex#L2945-L2990)可以解释如何让剩余碰撞和为零。还要让同一修正算子 $Y^m$ 保持整源格 $\mathcal L$，使提升估值至少为 $g_p-2\ell_p$，并把

$$
\mathcal L/(Y^m\mathcal L+p^{j_p}\mathcal L),
\qquad j_p=\lceil2mfa/p\rceil
$$

的归一化指数估值控制在 $3\ell_pJ$ 以内，其中 $J$ 是完整源空间维数。直接使用 $p^{j_p}\mathcal L$ 只能保证 $j_pJ$ 的预算，在该例中同样超出允许量。标记条件控制碰撞出现的位置，整化指数则取决于算子的初等因子。仅有保整性和乘积指数的次可加性，仍允许许多方向同时出现大初等因子。

**复核重点**是解释单个标记素点的算子为何具有足够小的截断指数，并验证所有标记处合成后再取 $m$ 次幂仍达标。对应 [`IsMarked.hasType_markOperator`](../../src/New/Columns/MarkedPrimeType.lean#L15)、[乘积指数界](../../src/New/Columns/LocalStatement.lean#L233)和[共同整除子格](../../src/New/Columns/LocalStatement.lean#L285)。若此处超支，A 给出的 $\delta$ 将无法按原定方式进入余体积比较。

### B．局部筛核能否给出近最优的全局二次矩

[创新稿的填充估计](../../summaries/RH.main-innovation.zh.tex#L1977-L2007)要求

$$
\sum_s\|P^*\rho(s)P\|_{\mathrm{HS}}^2
\le (1+9b^{-4})\frac{J^2}{\deg_{\rm Bes}\operatorname{mass}_r}.
$$

主项常数直接影响秩。若右侧系数只能做到固定的 $C>1$，稿中对已有子空间 $F$ 的投影平均上界将变为 $J\sqrt{C\dim F/D}$。当 $\dim F/D$ 接近 $1-4/b^2$ 时，该上界会超过 $J$，因而无法保证下一次平移还能增加秩。这里需要误差随 $b$ 衰减。

[有限处频率估计](../../summaries/RH.main-innovation.zh.tex#L2352-L2386)保留了分母指标的六次幂，并在最低层取得 $1+b^{-6}$ 的主项。这些是积极依据。但非零频率上界仍含 $b^{n^9f}$，此处 $n=\varrho+1$ 为局部标架参数。对各有限处分量均为单位的频率，指标与分母因子都可以等于 $1$。仅靠这个有限处界不能保证总误差小于主项的 $O(b^{-4})$。

**复核重点**是无穷处频率衰减、全局频率求和与固定向量节省如何共同保持主项常数，以及补集能量能否达到 $b^{-12}|\bar S|J$。对应[无穷处带限条件](../../src/New/Filling/BesselSystem.lean#L71-L77)、[全局筛估计](../../src/New/Filling/GlobalSieve.lean#L172)、[固定向量二次矩](../../src/New/Filling/Moments.lean#L105)和[补集二次矩](../../src/New/Filling/Moments.lean#L189)。取得这两项二次矩后，稿中的正型递推及[选取少量平移的论证](../../summaries/RH.main-innovation.zh.tex#L2595-L2616)可信。

### C．能否找到整除程度不超过预算的实际 theta 系数

A 对相关系数给出估值下界。C 的单方向比较另外需要一个存在性结论，要求某个实际系数在共同缩放后具有估值上界。两者的逻辑方向不同。

[创新稿中的配对与阶乘计算](../../summaries/RH.main-innovation.zh.tex#L4664-L4769)说明可以安排所需次数，并支付相应的阶乘损失。即使每个候选单项式的估值都符合预算，同阶项相加后仍可能相消，所有可用系数也可能具有额外的公共整因子。

按 [`Data.depth_indicator_jet`](../../src/New/Rows/GluedFormTheta.lean#L33) 的实际量词，给定允许的次数后，先要选一个非零缩放量 $t$，使所有复共轭满足

$$
|\sigma(t)|\le\exp(fmb/k).
$$

随后对每个允许的模数、素数 $p$ 及嵌入，在相应指示函数数据中找到规定次数的系数，使归一化后的估值至多为 $F(p)=\sum_\sigma A_p(\kappa(\sigma),\sigma)$。例如 $p\ge x_1$ 时 $F(p)=0$，此时仍须取得归一化后 $p$ 进模长至少为 $1$ 的系数。逐处任意更换缩放量会破坏共同高度控制。

**复核重点**是说明如何排除所有可选系数同时发生额外整除，并证明共同缩放的复共轭大小可控。其下游目标为[单方向逆比值高度界](../../src/New/Rows/HeckeValueHeight.lean#L154)

$$
\operatorname{ht}(\mathrm{ratio}^{-1})\le6\eta-u,\qquad
\eta=\frac{fa(\log b)^3}{mk}.
$$

这里 $u$ 为单方向代价。若丢失 $-u$，各层合并后便无法恢复 $h=mku$，余体积两侧的高度主项也就无法按稿中的方式消去。

## 三、信心与复核顺序

下表保留本次阅读的主观判断。数值没有经过统计校准，也不表示 Lean 编译或形式化验证的成功率。

| 判断对象 | 主观信心 |
| --- | ---: |
| 给定主不等式，能够推出 RH | 99% 以上 |
| 给定 A、B、C，能够推出主不等式 | 99% 以上 |
| 共同参数体系能够支撑整条路线 | 约 95% |
| 整条路线最终能够成立 | 约 85% |
| 当前两稿已经足以通过整篇独立验收 | 65%–75% |

复核顺序建议先 A、再 B、最后 C。A 有固定惰性素数这个可直接检验的例子。B 应追踪从局部到全局的常数损失。C 应核对共同缩放的量词和避免系数相消的依据。上述前提一旦得到确认，余体积比较和解析收尾无需因同一问题重复补写。
