# RH 双文稿审核队列删项记录（2026-12-25）

按[文稿可重建性判据](../RH_TWO_TEX_REVIEW_LOOP.md#缺口判据)，前 8 项可以用现有文稿、声明的假设和允许的背景继续推导。经用户确认，从默认队列移除这 8 项及上游对它们的 9 条旧依赖引用。此次操作是人工删项，未启动独立复核。队列由 33 项开放、29 项关闭变为 25 项开放、29 项关闭。

1. **`IntegralPlace.md_evalPlaces_rpow_half`**。假设同时给出非零元 $x$ 和 $x^{-1}$ 在 $T$ 外整。有限处乘积公式的不等式分别用于两者，利用模数的乘法性取倒数，就得到等号。再用 `md_eq_inv_genIndex` 换回局部模数，平方根恰好抵消复处范数中的平方，给出所需的无穷处模长乘积的倒数。[有限处乘积公式与模数约定](../../src/Lib/Adelic/Adeles/FinitePlaceDensity.lean#L123)

2. **`Filling.exists_hasSum_cosetAmplitude`**。从非零振幅块取一项。所有顺序主子式非零，故可用大胞分解及其唯一性按 Weyl 参数和左右幺幂元重排。此时 link 是中间因子作用的图，固定 link 即固定该因子及其末坐标 $t$。酉关系给出各嵌入处的 $|t|^2-N^2\ge 0$，判别量非零使不等式严格。固定 Weyl 参数后，每个有理项在充分大的 $T$ 外整。正文的绝对可和界可作支配，故逐纤维取极限再求和即可恢复块振幅。[大胞分解与唯一性](../../src/Lib/DiscreteSeries/Bruhat/BigCell.lean#L517) · [振幅的绝对可和性](../../summaries/RH.main-innovation.zh.tex#L1367) · [标架配对与正性](../../summaries/RH.main-innovation.zh.tex#L1522)

3. **`Filling.energy_sub_cut_le`**。文稿已在相同截断权重和 Haar 测度下，对完整核与截断核之差给出全类绝对尾界。限制到任意有理项子集只会缩小这个界。由三角不等式控制各块的振幅差，以非负项和的平方控制平方和，再按能量定义除以幺幂余体积的平方。现有尾界中的 $b^{-k^3 f}$ 足以吸收有限层级群的计数因子，得到 $b^{-30}d_1$。[定量截断尾界](../../summaries/RH.main-innovation.zh.tex#L1415) · [能量归一化](../../summaries/RH.main-innovation.zh.tex#L1566)

4. **`Filling.link_besselU_mul`**。link 由同时正交于 $X$ 和 $\gamma X$ 的向量及其在中间商 $X^\perp/X$ 上的两组坐标定义。幺幂元保持旗标，并在这个商上作用为恒等。对 $u^{-1}\gamma u'$ 的见证向量 $y$ 作换元 $y\mapsto uy$，便得到 $\gamma$ 的见证向量，两组商坐标都相同。用逆元作反向换元即得子空间相等。[幺幂元的分块作用](../../src/Lib/Adelic/Witt/FrameAction.lean#L169) · [link 的定义](../../src/New/Filling/EichlerFlag.lean#L59)

5. **`Filling.one_le_xRowsIndex_and_saturationIndex`**。两个指数都需验证有限，因为无限指数在这里记为零。层级正规形给出逐行的三角关系，可将后续迷向标架行消到前面的行张成空间内。于是所比较的行格张成同一有理空间。同样地，标架列格与其饱和格也张成同一空间。取独立子式并清分母，两处商均有限，故指数至少为一。将行格论证也用于逆元，再用本层顺序主子式非零，便得到 `classGauge` 的分子与分母都为正。[正规形中的三角关系](../../summaries/RH.main-innovation.zh.tex#L1515) · [指数与 classGauge 的定义](../../src/New/Filling/BoxPartition.lean#L341)

6. **`Filling.IsNear.le_classSize_and_cellMass_le`**。两条界都取同一个 $x=\prod_v|\Phi_v(\mathrm{termDisc}(\gamma))|\ge 1$。近项的两个标架都在盒内，故 Gram 条目及其顺序子式有上界。代入顶层 `classSize` 给出第一条下界。对第二条，将各处实 Gram 判别量写为有理判别量的模乘以标架缩放因子，代入 `cellMass` 后在所有无穷处相乘。用本项容许性假设中的 `packetConst_mul_mass_le` 控制余体积和形式次数，余下是同一组尺度的幂次比较。这一步只使用局部质量的显式表达式。局部开胞测度的构造另由队列中的 `BesselSystem.open_cell` 处理。[盒内 Gram 条目界](../../summaries/RH.main-innovation.zh.tex#L1126) · [判别量缩放](../../src/New/Filling/NearTerms.lean#L233) · [容许性条件](../../src/New/Filling/Setup.lean#L300)

7. **`lintegral_mul_le_of_frameMatrix_le`**。先用轨道积分公式沿整个幺幂群分解。权重 $w$ 在轨道上恒定。对有支撑的轨道取一个支撑点为原点，假设把其余支撑点的标架参数限制在半径 $R$ 的坐标盒内。沿核子群 $U^0$ 的积分按假设至多为 $K$，剩余复坐标的盒体积至多为 $(2R)^{2n^2}$。乘回商空间上 $w$ 的积分即得目标。[轨道积分公式](../../src/Lib/Adelic/QuotientMeasure/Packing.lean#L91) · [含支撑假设的目标声明](../../src/New/RealPlace/SobolevCell.lean#L38)

8. **`norm_sectionMatrix_le`**。主稿已把截面写成两个独立变量 $Z,W$ 的全纯矩阵函数，最后限制到 $W=Z^*$。利用球内对矩阵、逆矩阵和角缺陷的统一界，逐因子估计该显式公式，可将乘积球上的截面范数控制在 $P^{12}$。在半径 $r$ 的球内应用全纯函数的 Cauchy 估计，再限制回 $Z\mapsto(Z,Z^*)$，给出所需的实导数界 $2P^{12}/r$。[截面公式](../../summaries/RH.main-innovation.zh.tex#L925) · [独立变量延拓](../../summaries/RH.main-innovation.zh.tex#L979) · [有界全纯函数估计](../../src/Lib/General/Analysis/HolomorphicIntegral.lean#L87)

## 第二次人工删项

按用户确认的口径，判断命题正确，且依据两稿充分推导后有把握补齐证明，即可移除。此次对照 Lean 核对了下述路线，未启动独立复核。默认队列由 25 项开放、29 项关闭变为 24 项开放、29 项关闭。

9. **`Data.volume_iota_eq_prod_liftVolume`**。核心稿需要同一扭曲下的体积比。主稿已将两个内积展开中的共同陪集项写成同一 Hecke 元的作用。对单位元和该元的幂比较迹，得到维数相等和行列式相等。于是只要把整链的 Gram 形式沿交换三角形逐行降到首箭头，就得到 $Z(\theta)=|c(\theta)|^D\prod_j\lambda_j(\theta)$，其中 $c=\mu/\prod_j a_j$。[核心稿的用法](../../summaries/RH.core-proof.zh.tex#L50) · [共同陪集项](../../summaries/RH.main-innovation.zh.tex#L2813) · [主稿的递推](../../summaries/RH.main-innovation.zh.tex#L2953)

   从首箭头的伴随核出发，比较一个方格内先提升后下降与先下降后提升的两个复合核。在有限矩阵变量上交换前两个块，对新增的自由块取平均，再用有限 Fourier 变换和矩阵 Gauss 和处理伴随式。这样递推出下一格的下降数据。若整行复合把某向量送到零，逐格下降把问题归到短一行的复合与首箭头的伴随复合。后者单射，从零长度的等距嵌入归纳即得整链单射，故对每个允许的扭曲都有 $Z(\theta)\ne0$。[单格比较](../../src/New/Exchange/OneSquare.lean#L49) · [下降数据及伴随式](../../src/New/Exchange/SquareLawFourier.lean#L202) · [整链单射](../../src/New/Exchange/ChainNorms.lean#L53)

   在适配扭曲族上与未扭曲值取比，固定因子相消，扭曲层级范数的整数幂在对应有限处是单位。单格剩余的 $L$ 值乘积可拆成至多 $t$ 个低点比值的平方，故一格计入至多 $2t x^{999}$。长度 $n$ 的行降到下一行至多用 $n-1$ 个这样的因子，累加在 $m^2$ 个因子的预算内。终层配对换算只再引入固定因子及剩余环大小的整数幂，得到主稿所用的 $2m^2t x^{999}$ 界。[单格代价](../../src/New/Exchange/CostOfSquares.lean#L54) · [逐行累加](../../src/New/Exchange/TriangleNorms.lean#L54) · [终层换算](../../src/New/Rows/RowVolume.lean#L47) · [体积比的高度界](../../summaries/RH.main-innovation.zh.tex#L3194)

## 第三次人工删项

经用户确认，按[最新复核判据](../RH_TWO_TEX_REVIEW_LOOP.md)从默认队列移除以下 7 项。开放项由 24 项减至 17 项，已关闭项仍为 29 项。保留项中，移除了 `Filling.energy_fixingSet_le` 对第 15、16 项的引用，以及 `Filling.enorm_amplitudeSum_le_classSize` 对第 14 项的引用。`norm_schurJet_le` 保留。此次为人工删项，未启动独立复核。

10. **`openCellChart_jacobian`**。用截面列公式对对数导数作合同变换，按标架块读出三角形式。Gram 坐标块与合同变换的体积修正合计给出 $g(Z)^{r-2n}=g(Z)^{k-1}$，左右紧群块给出两项 Cayley 密度。[主稿的坐标公式](../../summaries/RH.main-innovation.zh.tex#L1043) · [Jacobian](../../src/New/RealPlace/CellNeighbourhood.lean#L67)

11. **`le_lintegral_of_gramSection`**。对单射开胞图应用 Haar 换元不等式，利用左不变性消去旋转。将左侧列坐标按归一化密度平均，右侧按完整 Cayley 坐标积分，得到 $c_G=\operatorname{vol}U(k)\operatorname{sphereDensity}(k,1)/\operatorname{vol}U(r)$。[换元](../../src/Lib/DiscreteSeries/Haar/CompactDualMeasure.lean#L135) · [列坐标积分](../../src/Lib/DiscreteSeries/Haar/SphereFibreIntegral.lean#L13)

12. **`lintegral_gramSection_integral_le`**。在 Gram 矩阵的 $2n^2$ 个实坐标上取边长 $P^{-8}$ 的立方体。用截面导数界控制逐坐标微分，将积分变量的共轭作用吸入测试函数，再用轨道积分、导数词的 Schur 界与 Sobolev 迭代得到 $P^{2000n^2}$ 的损失上界。[导数词](../../summaries/RH.main-innovation.zh.tex#L856) · [Sobolev 迭代](../../src/Lib/General/Analysis/ZpowSum.lean#L66)

13. **`BesselSystem.open_cell`**。用双陪集分解移到截面，以管状邻域构造共同紧集和归一化概率测度。主稿取 $M=\rho^{9n}/g(Z)$、$P=M^{45n^2}$，上项损失为 $M^{90000n^4}$，余下预算可吸收管状邻域和轨道展开的因子。商空间平方积分归一化与 Schur 常数合给 $|I|^2/\deg$。[主稿参数](../../summaries/RH.main-innovation.zh.tex#L1126) · [管状邻域](../../src/Lib/DiscreteSeries/Bessel/RealMeasures.lean#L162)

14. **`Filling.enorm_amplitudeSum_le_classSize_top`**。按双陪集换权重并选取近代表。将各无穷处开胞估计相乘，用局部质量乘积界控制全核积分，再用同一权重下的截断尾界控制核差，两项各占 $\nu_U\,\mathrm{classSize}/2$。[尾界](../../summaries/RH.main-innovation.zh.tex#L1415) · [质量乘积](../../src/New/Filling/SchurTest.lean#L72) · [最高层估计](../../src/New/Filling/BlockBound.lean#L304)

15. **`Filling.exists_isFillingLevel`**。对任意共轭稳定的有限素点集，用迹一元和斜共轭单位归一化测度，用范数为负一的整元组成双曲对，再以 Eichler 公式构造轨道截面。主稿已核对整环自对偶性、秩和 zeta 界。[局部层级](../../summaries/RH.main-innovation.zh.tex#L1796) · [Eichler 公式](../../src/Lib/Adelic/Adeles/FinitePlaceDensity.lean#L263) · [局部模型](../../src/New/Filling/GlobalToLocal.lean#L102)

16. **`Filling.sieve`**。在给定有限处筛系统的假设下，将各处核相乘，由顶层半正定性和 Fatou 引理逐层得到非负性与下半连续性。用单侧 Poisson 求和降层，零频率给主项，非零频率及非对角项用乘积公式、分母计数和前缀乘积的衰减控制。有限处筛系统本身的构造仍在队列中。[单侧 Poisson 求和](../../src/Lib/Adelic/Adeles/OneSidedPoisson.lean#L16) · [筛估计](../../src/New/Filling/GlobalSieve.lean#L172)

## 第四次人工删项

经用户确认，按[最新复核判据](../RH_TWO_TEX_REVIEW_LOOP.md#L19)从默认队列移除以下 10 项。开放项由 17 项减至 7 项，已关闭项仍为 29 项。累计人工移除 26 项，未启动独立复核。删项前的状态保存在 `harness/file_runs/rh_two_tex_review/before-removal-20261225-04-qp9e9a93.json`。

保留的 `Filling.energy_fixingSet_le` 移除了对第 24、26 项的旧依赖，仍保留 `Filling.IsFillingLevel.exists_finite_sieveSystem`。下列条目中的 Lean 链接用于核对目标与归一化。

17. **`Filling.exists_link_split_le_classGauge`**。先在两个 link 的交中分出两端都正交于 $z$ 的部分，再依次补成公共空间和整个 link 的基。对整提升格用 Jacobi 正交补判别式公式，分离行格指数与饱和指数。最高层且两 link 相同时，固定向量条件使末两列的配对行列式在指定素点消失，给出额外的 $X$ 因子。[正交补公式](../../src/Lib/General/Algebra/LatticeComplement.lean#L76) · [分裂目标](../../src/New/Filling/LinkPairing.lean#L239)

18. **`Filling.pairInvariant_mul_le`**。对两侧分别作第 17 项的分裂。公共部分取商后的交叉配对非退化，同一约化条件使整提升的配对可被 $g$ 整除。用乘积公式和 Gram 行列式不等式得到 $(2/g)^{2if}$，其中 $i$ 是交在单侧 link 中的余维。[配对目标](../../src/New/Filling/LinkPairing.lean#L284)

19. **`Filling.sum_pairWeight_le`**。按公共子空间的余维 $m$、列类和约化标签分组。用 Minkowski 第二定理选短的正交补向量，按格点间距求和控制判别量权重。固定 Gram 块后按同余类计数，用两个方向的指数权重控制重数。除以 $\mathrm{countWeight}(m)$ 后每组余维的预算为 $2^{-m}\tau^2$，合计至多 $2\tau^2$。[入箱计数](../../summaries/RH.main-innovation.zh.tex#L1316) · [Minkowski 第二定理](../../src/Lib/Adelic/Reduction/MinkowskiSecond.lean#L161) · [权重总和](../../src/New/Filling/BlockBound.lean#L232)

20. **`Filling.tsum_amplitudeAbs_class_le`**。用标架体积比及其倒数作 Schur 权重，对双陪集及逆双陪集用 Cauchy–Schwarz。沿固定标架的幺幂方向平均，按行格的陪集分组，用 Hua 积分界控制剩余矩阵积分。薄类条件让两侧指数与主子式恰好组合为 $\mathrm{classGauge}$。[Hua 积分](../../src/Lib/General/LinearAlgebra/HuaIntegral.lean#L192) · [薄类估计](../../src/New/Filling/ThinClasses.lean#L131)

21. **`Filling.enorm_amplitudeSum_le_classSize`**。特征不相合时振幅为零。其余项按判别量范数是否严格超过 $N^f\mathrm{minorNorm}$ 分组。严格超过时必在最高层，用第 14 项。其余情形含等号，用第 20 项。每个有贡献的双陪集只计一个近代表。[振幅界](../../src/New/Filling/BlockBound.lean#L368)

22. **`Filling.energy_le_of_level_pairs`**。按 link 分组展开平方，保留指定集合中的同 link 对角项。其余配对用第 18、21 项及算术几何平均不等式，归入正反两个方向的权重。由第 19 项，除以 $\nu_U^2$ 后余项至多 $4C/\tau$，足以满足该层预算。[逐层估计](../../src/New/Filling/CrudeEnergy.lean#L108)

23. **`Filling.energy_le_of_level_lt`**。无相合项时用特征平移使振幅消失。逐层剥离最高可用层，对该层用第 22 项取空 link 集，其余部分用归纳假设。两部分相加的能量至多为各自能量之和的两倍，恰由相邻层预算的四倍比吸收。[低层归纳](../../src/New/Filling/CrudeEnergy.lean#L166)

24. **`Filling.energy_le_of_linkEnergy_le`**。按主稿拆开判别量非零与为零的截断振幅，分别用第 22、23 项。再用第 3 项控制全核与截断核之差。两次加权平方不等式均取 $\varepsilon=b^{-4}$，得到 $(1+b^{-4})^2w+b^{-12}C$。[主稿能量分解](../../summaries/RH.main-innovation.zh.tex#L1566) · [全核估计](../../src/New/Filling/CrudeEnergy.lean#L180)

25. **`Filling.energy_compl_besselS_le`**。在与 Bessel 约化像相同的那个因子上，各指定素点都固定首标架向量。零层正规形的范数一标量由整性与整族同余迫为一，此时该项属于 Bessel 子群，故补集排除零层。第 24 项取空 link 集、$w=0$、$C=d_1$，得到 $b^{-12}d_1$。[补集区域](../../summaries/RH.main-innovation.zh.tex#L1845) · [补集能量](../../src/New/Filling/Moments.lean#L189)

26. **`Filling.IsFillingLevel.sum_blocks_le_topKernel`**。固定末坐标 $t$，按列类与末列的正定分量分组。共同 Gram 矩阵使各块平方和可由非负二次型控制。对范数 $(t\bar t-N^2)/N$ 用单向量 Siegel 公式，利用局部常值性在充分小的 $L$ 上平均，再除以 $\mathrm{vol}(L)$ 和中间群质量比。这里只比较顶层核，有限处筛系统的构造仍待复核。[Siegel 公式](../../src/Lib/SiegelWeil/OneVector/OneVector.lean#L41) · [顶层核估计](../../src/New/Filling/FiniteSystem.lean#L156)

## 2026-12-26 人工确认关闭

用户确认认可上述全部 26 项的人工判断。第 14、18、20、21 项保留后续独立复核通过的记录。第 19、22 项由开放改为人工关闭，其余 20 项恢复登记并标为人工关闭。默认队列共 62 项，独立复核关闭 33 项，人工关闭 22 项，开放 7 项。此次调整未修改两份文稿，也未新增独立复核轮次。

变更前的队列备份为 `harness/file_runs/rh_two_tex_review/before-manual-close-20261226-v2o35jt4.json`。
