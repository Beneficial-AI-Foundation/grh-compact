# RH 双文稿开放项复审（2026-12-26）

范围为本次队列中全部 16 个开放项。依据[核心稿](../../summaries/RH.core-proof.zh.tex#L35)与[创新稿](../../summaries/RH.main-innovation.zh.tex#L16)，允许使用 Mathlib 和 src/Lib。只判断数学上是否有把握补齐，允许读者自行发现方法。下列 Lean 链接供核对目标、常数和用法。候选稿未计入正式稿。此次为 AI 阅读判断，未执行正式关闭或整篇验收。

**建议优先处理 4 项定量问题和 2 份退回稿。** 其余 10 项中，2 项可按本次尺度放过，8 项待前提落实后合并验收。这 8 项目前仍依赖未完成的工作。

## 有把握从现稿补齐的 2 项

1. [hasBandLimits_of_isCutBessel](../../src/New/RealPlace/BandLimits.lean#L43)。这次改变判断的依据是创新稿后面的[逐层积分](../../summaries/RH.main-innovation.zh.tex#L2268)与[两种频率估计](../../summaries/RH.main-innovation.zh.tex#L2283)。稿中已经把插入频率和逆坐标差都化成同一正交块上的 Fourier 配对。[背景中的 Plancherel 不等式](../../src/Lib/DiscreteSeries/Bruhat/BigCell.lean#L466)可沿用。复处要把格的体积换成投影到子空间后的欧氏体积。正交块有 $k-1=s+3n+1$ 个复维度，扣掉至多 $3n$ 条约束仍有 $s+1$ 维，逆权 $\|u\|^{-2s}$ 在零点的径向积分只剩 $\int_0^1 r\,dr$。因此有理由相信支撑回代、按大小分壳与加权积分能延续到复处。顶层用归一化相关向量的 Gram 核。底层用[全函数 Schur 界](../../summaries/RH.main-innovation.zh.tex#L916)控制主项，[截断误差](../../summaries/RH.main-innovation.zh.tex#L850)在范数上给 $b^{-5r^2}$，扣去 $d\Theta\le b^{4r^2}$ 仍有 $b^{-r^2}$。按[尺度](../../src/New/RealPlace/ComplexGauge.lean#L18)，$k\ge n^7$，足以支付底层取 $L=\rho$ 时的 $\rho^{10^9n^4+24k}$ 和所需的 $b^{-10}$ 节省。这是可信度判断，未逐行复算壳层常数。旧记录中的声明行号错误不构成数学障碍。
2. [Data.exists_besselSystem](../../src/New/Filling/FillingData.lean#L56)。第 1 项成立后，[峰值、归一化与截断](../../summaries/RH.main-innovation.zh.tex#L708)给的是同一对函数。全函数负责再生和空词 Schur 界，截断函数给顶层相关向量。紧侧按 Weyl 的正定 Gram 形式酉化即可与所选列权相容。没有额外的选取冲突。建议与第 1 项一起处理。

## 有明确返修位置的 2 项

3. [Data.seesaw](../../src/New/Seesaw/SeesawTheorem.lean#L135)。[正式稿](../../summaries/RH.main-innovation.zh.tex#L3145)需要一个对所有扭曲共用的非零标量，以及满足[联合不变性、系数预算和 N 处投影](../../src/New/Columns/ChainValuation.lean#L275)的有限核。对每个扭曲分别成立的比较式无法保证同一族输入的缩放。退回稿 `round-4b9murpz` 已给出统一构造。末对的 $\delta$ 仅作用于第二块的末坐标，见[对角修正](../../src/New/Seesaw/GoodDatumExists.lean#L26)。乘整个第二块会让其他坐标也带入负赋值。
4. [Data.Pair.exists_isIntegralMeasure](../../src/New/Selmer/ValueFamilies.lean#L30)。[正式稿](../../summaries/RH.main-innovation.zh.tex#L3373)的选点需要整系数。有限 Fourier 反演可能除以被 $\ell$ 整除的群阶，即使函数逐点取整值也不够。高度条件覆盖[所有分歧配对](../../src/New/Selmer/FitTwists.lean#L256)，不能靠秩一分支的 $z>m$ 排除 $z=1$。退回稿 `round-zqunac_n` 已将边界周期比接到 $N_Q\rho_\theta^2$。剪切求和按[剩余特征定义](../../src/Lib/General/Topology/LocalDefs.lean#L64)取 $\chi^{-1}(\det r)$。一般换基求和按[局部特征](../../src/Lib/ClassField/HeckeCharacter/LineParabolic.lean#L51)与[换基公式](../../src/New/Exchange/ExchangeDifference.lean#L32)保留基变换特征和模因子，只有整可逆时才简化。

两处错误都在退回稿中。修好后还须核对并合入相应构造，不能只改正式稿中的一句话。

## 仍应保留的 4 项

5. [BaseLevel.exists_diagOp_mem_ellIntegralForms](../../src/New/Patching/OnePrimeTie.lean#L190)。[现有谱投影](../../summaries/RH.main-innovation.zh.tex#L3843)除以特征值之差，同余时可能损失整性。[一阶 Ribet 元](../../summaries/RH.main-innovation.zh.tex#L3713)控制多项式的顶项，但从 $A-X_jB$ 的倍式提顶项时，$B$ 会乘上低一次的系数。需要解释怎样在整形式上消掉这部分，同时保住目标特征系处的估值。此处有实际的分母风险。
6. [crystalline_defect_le](../../src/New/Selmer/CrystallineBound.lean#L17)。[短回返条件](../../summaries/RH.main-innovation.zh.tex#L4177)能限制大权出现的位置。[局部对偶](../../src/Lib/ClassField/LocalDuality/CrystallineDuality.lean#L61)还要求杯积消失。目标中当 $2\lambda<Q$ 时，全秩项恰为零，余下只能按低跳跃重数 $\mu$ 计费。若 $\mu=0$，最小预算要求完全正交。即使已知有限指数，也无法排除正的损失。
7. [Lift.TameChart.killsCokernel_of_isKilledBy](../../src/New/Lift/SparseThickLetters.lean#L81)。由 $e\le p^m$，容许的指数只需取 $m(\deg q+1)$，一般按分歧指数 $e$ 计费就可能超支。多项式根数可以控制例外次数，但还需保证在整格上只有这些例外产生损失。有理周期上的湮灭关系本身不控制这个整指数。
8. [Lift.KummerChart.PairingSide.SidePairing.scaledCupBounds_of_killsCokernel](../../src/New/Lift/LongGap.lean#L331)。三份余核界保证分别存在提升，仍要使模幂配对的杯积成为[连续余边界](../../src/New/Lift/CupProductBound.lean#L66)。分别提升并不保证 Galois 与 Frobenius 作用下的差满足共同的整除条件。若再付随模幂增长的损失，目标所给的固定指数就不够。第 7、8 项适合同段解释，须分别核对这两种损失。

## 随前提一起验收的 8 项

以下每项只评价前提成立后的剩余工作。编号指向本记录中的项目。

9. [exists_isFamily](../../src/New/Selmer/ValueFamilies.lean#L111) 等第 4 项。整系数有限和通过 Artin 映射和逆幂换元给出所需的两个符号。辅助模数与 $\ell$ 互素，范数幂为单位。每次加点至多四个 Euler 因子，符合[选点预算](../../summaries/RH.main-innovation.zh.tex#L3385)。
10. [exists_mFoldTwist_selmerLengthLe](../../src/New/Selmer/TwistForRows.lean#L14) 等第 9 项。[两次选点](../../summaries/RH.main-innovation.zh.tex#L3542)已经把各行的行列式、值族、各次幂非平凡性放在同一个单位根元组上检验。核对首次求值与末次选点使用的是同一辅助集合即可。
11. [Lift.tame_types_exponent](../../src/New/Lift/ExponentTheorems.lean#L107) 等第 7、8 项。共同温和扩张可取分歧指数为 $p^j-1$（$1\le j\le r$）的最小公倍数，至多 $p^{r^2}$。[对偶张量](../../src/Lib/PadicHodge/Crystalline/PairingDefs.lean#L64)的多项式次数至多 $N^2$。三份提升可共用 $\kappa=r^2(N+1)^2$。取 $a=0$，温和时归一化 different 指数至多一，第 8 项所需的 $3\kappa+144(\eta+W)+12$ 在预算内。
12. [block_defect_le_at_place](../../src/New/Selmer/OnePlaceDefect.lean#L15) 等第 6、11 项。温和支由 $v_\ell(g_{\rm prod})\ge1$ 支付。晶体支取 $Q=kt$（此处 $t=D.t$），行块取 $x=1$，单跳块取 $x=t$。将 $\mu=\lfloor\mathrm{rk}(L)m/(kx)\rfloor$ 和 $x\le t$ 代入，去掉局部指数后至多为 $3\cdot10^5\mathrm{rk}(L)m\lambda/(kx)$，在[规定损失](../../src/New/Selmer/DeterminantBound.lean#L78)内。
13. [sum_blockLoss_le](../../src/New/Selmer/RibetElement.lean#L80) 等第 12 项。按块限制到各局部群，借局部对偶比较指数。各处局部次数之和为 $2f$，至多 $D.t$ 个秩一块各付 $1/D.t$ 份。总系数至多为 $2f(|r|+1)\le4f|r|$，对各块的不同模数也适用。
14. [ribet_columns](../../src/New/Selmer/RibetElement.lean#L122) 等第 13 项。稿中已有[偶余循环的三角消去](../../summaries/RH.main-innovation.zh.tex#L3585)和[一阶乘子](../../summaries/RH.main-innovation.zh.tex#L3638)。将目标列分为扭曲行块和 Tate 块，把晶体偏差计入各块的长度上界。合并时保留 $v_\ell(C^3d)$，其中 $C$ 为所选层级群阶。
15. [denominatorLe_rowBudget](../../src/New/Selmer/DenominatorBound.lean#L47) 等第 5、14 项。按标签和特征系选生成元，利用[互补空间测试](../../summaries/RH.main-innovation.zh.tex#L3566)排除剩余分量。有估值受控的整算子后，按维数累加给出投影配对的行列式界，三次整化因子已在第 14 项计入。
16. [exists_isFitFamily](../../src/New/Selmer/FitTwistsExist.lean#L24) 等第 10、15 项。把良好提升和秩一提升一次纳入[同一有限族](../../summaries/RH.main-innovation.zh.tex#L3276)，模指数取 $\lfloor D.r\cdot\mathrm{rowBudget}\rfloor+1$。逐处预算乘 $\log\ell$，再用素因数分解对有限素数集求和。验收时检查[核心稿所需的同一扭曲](../../summaries/RH.core-proof.zh.tex#L43)同时满足互素性、两种分母界及分歧比值高度界。

## 复查顺序

先将第 1、2 项一起核定。第 3 项独立返修，第 4 项返修后连看第 9、10 项。第 5 项可单独处理。第 6 至 8 项解决后，沿第 11 至 15 项核对损失是否只计一次。最后用第 16 项检查同一扭曲和总预算。

## 复审后人工关闭（2026-12-26）

按用户指示，已将第 1、2 项依次标为人工关闭，并保留原依赖与历次反馈。未新增独立复核轮次，未修改两份正式文稿。已关闭 63/77 项，其中独立复核 39 项、人工关闭 24 项。其余 14 项保持开放。

变更前的队列备份为 `harness/file_runs/rh_two_tex_review/before-bessel-manual-close-20261226-00xsvo_a.json`。

## 两份退回稿的人工返修与关闭（2026-12-26）

3. [Data.seesaw](../../summaries/RH.main-innovation.zh.tex#L4446)。在[成对展开](../../summaries/RH.main-innovation.zh.tex#L4354)中，末对仅在第二块的末坐标 $e'$ 乘 $\delta$。该修正对其余坐标恒等，避免在共轭处引入负赋值。与 [GoodDatumExists](../../src/New/Seesaw/GoodDatumExists.lean#L26) 的对角元一致。
4. [Data.Pair.exists_isIntegralMeasure](../../summaries/RH.main-innovation.zh.tex#L3455)。一般换基使用基变换的局部特征乘 $|\det|_w^4$，在整可逆群上化为剩余特征。[剪切求和](../../summaries/RH.main-innovation.zh.tex#L3462)使用 $\chi^{-1}(\det r)$，在非单位上延零。分别核对了 [localChar](../../src/Lib/ClassField/HeckeCharacter/LineParabolic.lean#L51)、[换基求和](../../src/New/Exchange/BlockPartners.lean#L32)、[逆特征](../../src/Lib/General/Topology/LocalDefs.lean#L64) 和 [剪切求和](../../src/New/Exchange/StableSpaces.lean#L63)。

已将两份修正稿合入创新稿。两稿通过 XeLaTeX 编译。沿用原复核对其余步骤的判断，仅人工关闭第 3、4 项，未另做独立复核。现为 65/77，其中独立复核 39 项、人工关闭 26 项。第 9 项已可单独复核。

返修前的队列和文稿、修正记录及编译日志保存在 `harness/file_runs/rh_two_tex_review/manual-local-repairs-20261226-88qfymrg/`。

## 值族与共同扭曲复审（2026-12-26）

9. [exists_isFamily](../../src/New/Selmer/ValueFamilies.lean#L111) 可直接关闭。[整测度和加点公式](../../summaries/RH.main-innovation.zh.tex#L3403)已涵盖两个取值区间。由[有限处提升](../../src/Lib/ClassField/HeckeCharacter/CharacterLevels.lean#L41)，将插值点写成 $x/\bar x$ 的有限部分，对固定符号 $s$ 在 $\operatorname{Art}(x)^{-s}$ 求值，恰与逆特征对应。选点前就能固定整系数与求值点。按[算术 Frobenius 的逆元约定](../../src/Lib/PadicHodge/Characters/LocalCharacters.lean#L51)，两个方向均在检验集内。每次加点至多四个因子，损失至多 $4c\le8c$。分歧条件使选定处的温和生成元取非平凡的 $(q_w-1)$ 次单位根，故与一之差的估值至多为 $v_\ell(q_w-1)$。空模数起值非零且整，$N_Q$ 为单位，扣除起值后得到 $(m_0+1)v_\ell(\rho_{\theta^s})\le c$，满足[值族条件](../../src/New/Selmer/Corepresentable.lean#L60)。

10. [exists_mFoldTwist_selmerLengthLe](../../src/New/Selmer/TwistForRows.lean#L14) 可直接关闭。第 9 项和已通过独立复核的 [exists_anticyclotomic_twist](../../src/New/Selmer/TwistTheorem.lean#L103) 满足所需前提。对有限行族共取系数环。[Bloch–Kato 秩公式](../../src/Lib/PadicHodge/BlochKato/BlochKato.lean#L37)配合共轭负跳跃计数，在 $\ell$ 上方只用平衡式的主项。其余至多 $4f$ 个位置用[惯性核长度界](../../src/Lib/ClassField/GaloisCohomology/TameCocycles.lean#L55)，每处额外至多 $r_i C$。共轭标量差和两侧惯性行列式再用至多 $3r_i C$，合计在 $B_i=10fr_i C$ 内，其中 $C=\mathrm{crudeUnit}_\ell>0$。[两次选点](../../summaries/RH.main-innovation.zh.tex#L3542)共用 $Q$，首次值族只激活 $v_0$，逐点扩到 $Q$ 后再对全部行、符号及幂共同选点。令 $c=\eta_0=C$，得长度界 $(10fr_i+1)C$ 和估值界 $9C$。每个指定幂在各辅助处的惯性估值有限，故仍分歧。扭曲在 [$\ell$ 上方分解群及原标量惯性元上平凡](../../src/Lib/ClassField/Places/Conjugation.lean#L81)，扩系数后用对偶基逐坐标检验晶体关系即可保留长度上界。与[下游调用](../../src/New/Selmer/FitTwistsExist.lean#L35)一致。

按数学可重建性人工关闭以上两项，未修改文稿，未新增独立复核。现为 67/77，其中独立复核 39 项、人工关闭 28 项。第 16 项仍等待第 15 项。

变更前的队列备份为 `harness/file_runs/rh_two_tex_review/before-twist-manual-close-20261226-ea5sc568.json`。

## 第 11 至 16 项按前提成立人工关闭（2026-12-26）

按用户要求，以下六项只验收从前提到结论的推导。前提必须达到所引声明的完整强度，包括整性、量词与数值界。第 5 至 8 项继续单独补写。队列保留全部直接依赖及历次反馈。下列编号列出本次关闭时每项仍依赖的未决前提，包含间接依赖。若前提的陈述或常数发生变化，须重新检查受影响的推导。

11. [Lift.tame_types_exponent](../../src/New/Lift/ExponentTheorems.lean#L107) 依赖第 7、8 项。共同温和扩张及三份格的指数可统一取 κ=r²(N+1)²，杯积所需指数在给定上限内。
12. [block_defect_le_at_place](../../src/New/Selmer/OnePlaceDefect.lean#L15) 依赖第 6、7、8 项。温和与晶体两支分别代入单处预算，低跳跃重数及局部次数的归一化一致。
13. [sum_blockLoss_le](../../src/New/Selmer/RibetElement.lean#L80) 依赖第 6、7、8 项。按局部次数与块秩求和，合计系数至多为 4f|r|，适用于各块的不同模数。
14. [ribet_columns](../../src/New/Selmer/RibetElement.lean#L122) 依赖第 6、7、8 项。一阶 Ribet 元和逐块损失界给定后，可合并扭曲行块与 Tate 块，并保留三次整化因子。
15. [denominatorLe_rowBudget](../../src/New/Selmer/DenominatorBound.lean#L47) 依赖第 5、6、7、8 项。给定 Ribet 估计和整算子，互补空间测试与逐生成元的估值界给出行列式预算。
16. [exists_isFitFamily](../../src/New/Selmer/FitTwistsExist.lean#L24) 依赖第 5、6、7、8 项。共同扭曲已通过。给定行分母预算后，同一扭曲可覆盖两类提升，并按素数汇总。

关闭后为 73/77，其中独立复核 39 项、人工关闭 34 项，人工关闭数包含本次条件通过的 6 项。未修改两份文稿，未新增独立复核。队列备份为 `harness/file_runs/rh_two_tex_review/before-conditional-close-20261226-e3lkp486.json`。
