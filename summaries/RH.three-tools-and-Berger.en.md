# Extracting Reusable Mathematical Ideas from a Proposed Proof of the Riemann Hypothesis

**A short proof and quantitative refinement of Berger’s analytic boundary theorem**

Fix a prime $p$. Can we recover the supremum of a bounded analytic function on the open unit disk in $\mathbb C_p$ by evaluating it only at $\zeta-1$ for roots of unity $\zeta$ of order $p^2,p^3,p^5,p^7,\ldots$? **Yes. It suffices to keep the prime exponents.**

This is a special case of a more general selection rule. For a Lubin–Tate-like power series in [Berger’s Theorem A](https://perso.ens-lyon.fr/laurent.berger/articles/BDHOL.pdf#page=7), let $H_n$ consist of the points that first reach zero after $n$ iterations. Keep any subset $A_n\subseteq H_n$ at each level. Writing $D$ for the open unit disk, we prove that for every bounded analytic $f$ on $D$,

$$
\sum_{n\ge1}\frac{|A_n|}{n\,|H_n|}=\infty
\quad\Longrightarrow\quad
\sup_{a\in\bigcup_n A_n}|f(a)|=\sup_{x\in D}|f(x)|.
$$

The proof comes from a question about choosing a single twist in a proposed approach to the Riemann hypothesis. The twist must pass several tests at once. What happens if every candidate fails a test? Interpolating a high power turns small values into zeros, and each zero forces growth of a norm. **Counting only the points where a test fails** gives a [finite bound on their weighted proportions](#finite-bound). The selection rule follows by summing over levels.

[Part I](#part-i) explains three tools from the proposed argument. [Part II](#part-ii) follows one of them, the common twist, into $p$-adic analysis. Readers interested in the application can start with the [transfer of the method](#transfer) or go directly to the [statement and proof](#short-proof). The proof uses no assumption about the Riemann hypothesis.

*Adapted from the Chinese notes [Three Mathematical Tools in an Approach to the Riemann Hypothesis](RH.three-tools.zh.tex) and [How Finite Interpolation Shortens the Proof of Berger’s Theorem](Berger.applications.zh.md).*

<a id="part-i"></a>

# Part I. Three Mathematical Tools in an Approach to the Riemann Hypothesis

## 1. Simulating multiplicity with a chain of theta lifts

*How can the same error term in a prime sum enter an estimate many times?*

Over finite fields, Stepanov’s method constructs an auxiliary function with zeros of high multiplicity at prescribed points. A single point can then contribute many times to a count. The aim here is to achieve a similar effect over a number field, so that one volume comparison bounds $m$ times the same error term.

### One contribution per lift

A theta lift takes automorphic forms in one space to forms in another. Composing three lifts gives

$$
V_0 \xrightarrow{\Theta_1} V_1
    \xrightarrow{\Theta_2} V_2
    \xrightarrow{\Theta_3} V_3 .
$$

At each stage, we use the same congruence classes and weights to select prime powers. Consequently, the upper bound for the logarithm of the squared norm at each stage contains the same term $-\operatorname{rem}$, where $\operatorname{rem}$ denotes the weighted and rescaled remainder in the prime sum. The three stages together contribute $-3\operatorname{rem}$.

### Why does adding three copies of an inequality give no improvement?

Adding three copies of $\operatorname{rem}\le L$ also triples the right-hand side to $3L$. Dividing by three takes us back to the original bound. To gain anything, we need the contributions of the remainder to add up while keeping the total cost of the chain under control.

For simplicity, suppose that the chosen linearly independent vectors span the entire target space. Let $P$ be the volume of the parallelepiped they span, let $D$ be the dimension of the space, and put $V=(\log P^2)/D$. Write $E$ for the cost per dimension of clearing denominators. In this simplified setting, the comparison required by Theorems A, B, and C of the core proof outline takes the form

$$
\underbrace{h-3L}_{\text{arithmetic lower bound}}
\ \le\ V+E\ \le\
\underbrace{h-m\operatorname{rem}+L+E}_{\text{norm bound and denominator cost}} .
$$

Both sides have the same leading height term $h$. Cancelling it gives

$$
\operatorname{rem}\le \frac{4L+E}{m}.
$$

The key is that $L$ is a single error allowance for the entire chain. Dividing by $m$ yields a gain as long as $4L+E$ grows sufficiently slowly with the length of the chain. The full argument must also account for the few directions that the chosen vectors fail to span.

### Where does the square root come from?

If the estimates in the core proof outline hold, the weighted error in the prime sum satisfies

$$
R_M(x)\le \frac{\varphi(M)(\log b)^6}{m}+x^{-10^6}.
$$

For a fixed modulus $M$, take $\log b=x^\varepsilon$ and $\sqrt{x}\le m\le 2\sqrt{x}$. The first term is then at most $\varphi(M)x^{-1/2+6\varepsilon}$. The next two sections explain how to use the same chain in both comparisons and how to control one of the local costs.

*Sources.* See [The Core Ideas Behind the Proposed Proof of the Riemann Hypothesis](RH.core-proof.zh.tex), §§1 and 7. For the analogy with multiplicity and the choice of chain length, see Levent Alpöge, [A Remark](https://alpo.ge/remark.pdf), p. 1.

## 2. Controlling every stage with a single twist

*Why might a good parameter at each stage still fail to give a usable chain?*

Twisting weights the original arithmetic data by a multiplicative character $\theta$. Here the weight at stage $j$ must be $\theta^j$. Once we fix a prime $p$ and a $p$-adic embedding, the forward and reverse volume comparisons must use the same $\theta$ for their volume ratios to cancel.

### Two stages already reveal the difficulty

Suppose we choose a character $\alpha$ for the first stage and, independently, a character $\beta$ for the second. To combine the two choices, we need $\beta=\alpha^2$. Meeting the estimates separately gives no guarantee that this identity holds. The entire chain requires

$$
\exists\,\theta\quad\text{such that for every }1\le j\le m,
\quad\theta^j\text{ passes every test at stage }j.
$$

### Choosing all the parameters at once

Represent the twist by a tuple $\boldsymbol\zeta$ of roots of unity of $p$-power order. Taking the $j$th power raises each coordinate to the $j$th power. Once the constraints are expressed in terms of polynomials, we seek simultaneous bounds

$$
v_p\!\left(F_{i,j}(\boldsymbol\zeta^{\,j})\right)\le B_i+\Delta .
$$

Here $i$ indexes the tests, $B_i$ is an upper bound obtained at a known starting point, and $\Delta$ is the additional loss we can tolerate. The valuation $v_p$ measures divisibility by $p$, with the normalization $v_p(p)=1$.

### Locating the exceptional points

Choose the coordinates one at a time. With the other coordinates fixed, the substitution $T=\zeta-1$ turns the test at stage $j$ into a polynomial in $T$ through $\zeta^j=(1+T)^j$. A large valuation means a small absolute value, since $|x|=p^{-v_p(x)}$. For a root $\alpha$ of this polynomial, whenever $v_p(T)\ne v_p(\alpha)$ we have

$$
v_p(T-\alpha)=\min\{v_p(T),v_p(\alpha)\}.
$$

Thus a root can cause additional loss only when the two valuations coincide. For $n\ge1$, every root of unity of exact order $p^n$ gives the same valuation $v_p(T)=1/\varphi(p^n)$. These valuations are distinct, so each polynomial root can cause this extra loss on at most one level.

At each level, discard one nearest candidate for each such root and estimate the average loss over the remaining candidates. Together with the bounds at the starting points, this lets us look for a level at which the additional losses for all the tests are under control.

### A calculation by hand

Take $p=3$ and let $\zeta$ be a primitive ninth root of unity. Both $\zeta$ and $\zeta^2$ have order $9$, while $\zeta^3$ has order $3$. Applying $v_3(\xi-1)=1/\varphi(3^n)$ for $\xi$ of order $3^n$, $n\ge1$, gives

$$
v_3(\zeta-1)=v_3(\zeta^2-1)=\tfrac16,\qquad
v_3(\zeta^3-1)=\tfrac12 .
$$

A single choice meets the upper bound of $1/2$ for all three powers. The arithmetic application also requires simultaneous tests on the lengths of Selmer groups and on ratios of special $L$-values.

### A second way to study the same tests

The argument above tracks individual roots, as in [Key Innovations in the Approach to the Riemann Hypothesis](RH.main-innovation.zh.tex), §8. The Lean lemma [`exists_root_of_unity_eval_large`](../src/New/Selmer/RootsOfUnityPoints.lean#L18-L64) takes a different route. It assumes that every candidate fails at least one test and derives a contradiction from the growth of Gauss norms. This works uniformly in the degrees of the polynomials.

The second argument suggests a question that makes sense for any bounded analytic function. If the function is small at only **some** of the candidates, how much growth do those points force? [Part II, §2](#transfer) explains how keeping track of their number leads to the selection rule.

## 3. Eliminating Frobenius pairings simultaneously

*How can we impose new divisibility conditions while preserving those already satisfied?*

When we take higher derivatives of theta functions, the directions of differentiation at different positions can interact. A typical cross term has the form

$$
U^{[p^e]}\!\cdot U'=\sum_i U_i^{p^e}U'_i .
$$

The brackets indicate coordinatewise exponentiation. In characteristic $p$, raising to the $p^e$th power preserves addition. This is the property of Frobenius used here. The aim is to make many such pairings vanish simultaneously modulo prescribed moduli.

### A three-dimensional example

Let $U=(x,y,z)\in\mathbb Z_p^3$. Since $x^{p^e}\equiv x\pmod p$, requiring the pairings of $U^{[p^e]}$ with $(1,1,0)$ and $(0,1,1)$ to vanish modulo $p$ gives precisely

$$
x+y\equiv0\pmod p,\qquad y+z\equiv0\pmod p .
$$

The first condition gives $x=-y+pa$. Retain this parametrization and impose the second condition to obtain $z=-y+pb$. The admissible directions are therefore exactly

$$
(x,y,z)=y(-1,1,-1)+a(p,0,0)+b(0,0,p),
\qquad a,b,y\in\mathbb Z_p .
$$

Taking these three basis vectors as columns in the indicated order gives determinant $-p^2$. The new lattice has index $p^2$ in the original lattice. Together, the two conditions cost two units of determinant valuation. A further condition $x-z\equiv0\pmod p$ holds automatically and costs nothing.

### Handling many interdependent directions

Impose each new condition inside the current lattice. For a linear condition, choose a basis vector on which the linear functional has minimum valuation. Use it to make the functional vanish on every other basis vector. Only the chosen vector needs to be scaled by a suitable factor, and all previous conditions remain satisfied.

In the full pairing problem, all columns at the same position $\tau$ and of the same height $h$ share a set of directions. If the corresponding change-of-basis matrix $M_{\tau,h}$ occurs $k_{\tau,h}$ times in the product of minors, the total contribution to the valuation is

$$
\sum_{\tau,h} k_{\tau,h}\,v_p(\det M_{\tau,h}) .
$$

When a pairing can be eliminated at either end, compare the two costs and choose the cheaper end. For instance, suppose either choice increases the determinant valuation of one matrix by one. If the two matrices occur twice and seven times respectively, the costs are two and seven. All columns sharing the chosen matrix must use the same new directions. This is why the multiplicities enter the [simultaneous change-of-basis lemma](../src/New/Curve/JetDivisibility.lean#L24-L53) and its [proof in mathematical prose](https://nasqret.github.io/riemann-rev/writeup/browse/proof-150-exists_null_coupling_frames.html).

### How the three tools work together

The chain of lifts makes the same remainder appear $m$ times. A common twist ensures that both volume comparisons use the same chain. Eliminating pairings controls local losses in divisibility. Together, these steps aim to preserve a gain when we finally divide by $m$.

*Sources and scope.* The [technical notes](RH.main-innovation.zh.tex), §§4, 6–7, and 9, identify three issues requiring verification in that account. These concern the integrality of the Hecke correction operators, the global energy bound, and cancellation among terms of the same order in the Taylor coefficients. None enters Part II. For further context, see [Rozsavolgyi’s exposition](https://aleph1.fr/maths/rh-grh/synthese_en.html), especially §4 and Appendix C.4, and the [literature review of the three tools](RH.three-tools.prior-art.zh.md) in Chinese.

---

<a id="part-ii"></a>

# Part II. How Finite Interpolation Shortens the Proof of Berger’s Theorem

[Berger’s Theorem A](https://perso.ens-lyon.fr/laurent.berger/articles/BDHOL.pdf#page=7) gives a set on which every bounded analytic function on the open $p$-adic unit disk has its full supremum norm. Such a set, enumerated by points approaching the edge of the disk, is called an *analytic boundary*. Berger takes all the zeros of the iterates of a Lubin–Tate-like power series.

How many of these zeros can we discard? Berger’s [Lemma 1.1.3](https://perso.ens-lyon.fr/laurent.berger/articles/BDHOL.pdf#page=6) already allows us to remove the zeros of any one nonzero bounded analytic function, in particular any finite set. Here we give a sufficient condition expressed solely in terms of **how many points we keep at each level**. We also bound the weighted sum of the proportions of small values over a finite range of levels.

The Lean formalization cited below covers the original polynomial lemma. The short proof, selection rule and finite estimate in this note have yet to be formally verified in Lean. We make no claim of priority for these deductions.

## 1. Which steps does the short proof save?

After stating Theorem A (Theorem 1.2.2), [Berger](https://perso.ens-lyon.fr/laurent.berger/articles/BDHOL.pdf#page=7) develops the estimates needed for the proof in the second half of §1.2 and in §1.3. The comparison below concerns only the steps needed for this theorem.

| Step | Berger’s proof | The short proof |
|---|---|---|
| Describe the zeros at each level | Compute their number, radii, and pairwise distances. | Keep the counts and radii, and use the chain rule to compute derivatives. |
| Control the values | Estimate the trace operator and deduce the vanishing of moments of all positive orders. | Interpolate a high power of the function at finitely many points of one level. |
| Construct auxiliary functions | Choose zeros level by level to construct auxiliary functions with prescribed growth. | Work with one level at a time and compare Gauss norms at two successive radii. |
| Draw the conclusion | Show that an analytic boundary remains after deleting finitely many initial levels. | Give a selection rule and bound the weighted sum of the proportions of small values. |

The main savings are the trace estimates and the construction of auxiliary functions across infinitely many levels. Both are replaced by one finite interpolation formula at each level. Berger’s trace and moment results remain useful in their own right.

<a id="transfer"></a>

## 2. From a common twist to a count of small values

### What the original lemma does

Write $D=\{x\in\mathbb C_p:|x|<1\}$, with $|p|=p^{-1}$. For a power series analytic on $D$, the Gauss norm at radius $0<r<1$ is

$$
\left\|\sum_i u_i X^i\right\|_r=\max_i |u_i|r^i.
$$

The one-variable step in the common twist construction starts with finitely many polynomials $F_i$ with integral coefficients. Fix $0<r<1$ with $|p|<r^{p-1}$ and positive lower bounds $\|F_i\|_r\ge y_i$. For sufficiently large $N$ and a sufficiently large coefficient ring, the [original lemma](../src/New/Selmer/RootsOfUnityPoints.lean#L18-L64) finds one $\zeta$ such that

$$
\zeta^{p^N}=1,\qquad |F_i(\zeta-1)|\ge r y_i\quad\text{for every }i.
$$

The order of $\zeta$ can be smaller than $p^N$. The bound on $N$ is uniform in the polynomial degrees.

Suppose that at every candidate some test fails. For each $1\le n\le N$ and each zero of $Q_n(X)=(1+X)^{p^n}-1$, choose one failing factor of $\prod_i F_i$. The proof uses a Lagrange interpolation identity for a power of this product. Two features explain why it works.

1. **The exponent grows with the level.** At a zero $a$ of $Q_n$, we have $|Q_n'(a)|=|p|^n$. The interpolation denominator thus costs $|p|^{-n}$. The failing factor has absolute value less than $r$ times its norm at the starting radius. Choose an integer $K>0$ with $r^K<|p|$. Raising to the power $Kn$ makes the relative contribution at most $(r^K/|p|)^n$.
2. **Growth adds across levels.** Comparing the Gauss norms of the product at $r^{1/p^{n-1}}$ and $r^{1/p^n}$ forces the logarithm of the norm to increase by at least a fixed positive multiple of $1/n$. These increments cannot persist, since the product has integral coefficients and its norm is at most one.

The [structured exposition of the same Lean proof](https://nasqret.github.io/riemann-rev/writeup/browse/proof-138-exists_root_of_unity_eval_large.html) details the interpolation identity in step 1.13 and the comparison of norms in steps 1.15–1.18.

### What changes in the application

For Berger’s theorem we work with one bounded analytic function $f$. We replace $Q_n$ by the iterate $P_n$ and interpolate $f^{Kn}$ only at a subset $S_n$ of the points that first reach zero at level $n$. **The interpolation denominator comes from the full iterate $P_n$, while the zero count comes from $S_n$ alone.**

Indeed, for a selected point $a$, the function

$$
\frac{P_n(X)}{(X-a)P_n'(a)}
$$

takes the value one at $a$ and zero at every other zero of $P_n$. Omitting terms from the interpolation sum leaves the denominators of the remaining terms unchanged. The ultrametric inequality bounds the sum by its largest term, regardless of the size of $S_n$.

Subtracting this interpolant from $f^{Kn}$ gives at least $|S_n|$ zeros. If the level has radius $r_n$, each such zero contributes $\log(r_{n+1}/r_n)$ to the lower bound for logarithmic growth. Dividing by the exponent $Kn$ gives the weight

$$
\frac{|S_n|}{Kn}\log\frac{r_{n+1}}{r_n}.
$$

For Berger’s iterates, the logarithmic gap between radii is proportional to $1/|H_n|$. This explains both factors in the denominator of the selection rule.

<a id="short-proof"></a>

## 3. A short proof and a criterion for discarding points

### Setting

On the disk $D=\{x\in\mathbb C_p:|x|<1\}$, normalize $|p|=p^{-1}$. Following [Berger’s Definition 1.2.1](https://perso.ens-lyon.fr/laurent.berger/articles/BDHOL.pdf#page=6), take $q=p^s$ with $s\ge1$ and a power series $P(X)=\sum_{i\ge1}c_iX^i\in\mathcal O_{\mathbb C_p}[[X]]$ with integral coefficients satisfying

$$
0<v_p(c_1)\le1,\quad |c_q|=1,\quad P(X)\equiv c_qX^q\pmod{c_1}.
$$

Put $b=|c_1|$, $P_0(X)=X$, and $P_n=P^{\circ n}$. For $n\ge1$ let

$$
H_n=\{a\in D:P_n(a)=0,\ P_{n-1}(a)\ne0\}.
$$

**Proposition (selecting points by level).** Choose any $A_n\subseteq H_n$ at each level. Entire levels may be empty. If

$$
\sum_{n\ge1}\frac{|A_n|}{n\,|H_n|}=\infty,
$$

then every bounded analytic function $f$ on $D$ satisfies

$$
\sup_{a\in\bigcup_n A_n}|f(a)|=\sup_{x\in D}|f(x)|.
$$

This is the norm identity required of an analytic boundary. The radii of the levels tend to $1$, so the selected points also meet the requirement that they approach the edge of the disk. The supremum need only be approached.

### Step 1. Compute the interpolation denominators at each level

Since $c_1$ divides $q$, the series $P'/c_1$ has constant term $1$ and all its other coefficients are integral. Thus $|P'|=b$ on $D$. The chain rule gives $|P_n'|=b^n$, so all zeros are simple.

The Newton polygon of $P(X)/X$ has a single segment of negative slope, from $(0,v_p(c_1))$ to $(q-1,0)$. Hence the first level contains $q-1$ points, all of absolute value $b^{1/(q-1)}$. If $b^{1/(q-1)}\le |y|<1$, the negative-slope portion of the Newton polygon of $P(X)-y$ runs straight from $(0,v_p(y))$ to $(q,0)$. Thus $y$ has $q$ preimages, each of absolute value $|y|^{1/q}$. Iterating gives

$$
d_n=|H_n|=(q-1)q^{n-1},\qquad |a|=r_n=b^{1/d_n}\quad(a\in H_n).
$$

### Step 2. Turn small values into zeros

Write $\|\sum u_iX^i\|_r=\max_i |u_i|r^i$ for the Gauss norm and set $M_n=\|f\|_{r_n}$. By the maximum modulus property of the Gauss norm, $M_n$ increases to $M=\sup_D|f|$.

Given $0<c<t<M$, choose a positive integer $K$ such that $(c/t)^K<b$. Fix a level with $M_n>t$, and let $S_n$ be any subset of that level on which $|f(a)|\le c$. Put $k=Kn$ and form the finite sum

$$
I_n(X)=\sum_{a\in S_n}f(a)^k\,\frac{P_n(X)}{(X-a)P_n'(a)}.
$$

Each quotient $P_n(X)/(X-a)$ has integral coefficients. Indeed, for any bounded power series $g$, the coefficient of $X^j$ in the divided difference $(g(X)-g(a))/(X-a)$ is $\sum_{i>j}g_i a^{i-1-j}$. The ultrametric inequality now gives

$$
\sup_D|I_n|\le c^k b^{-n}<t^k.
$$

Moreover, $I_n(a)=f(a)^k$ for every $a\in S_n$. We may therefore write

$$
f^k-I_n=\left(\prod_{a\in S_n}(X-a)\right)G_n,
$$

where $G_n$ is analytic on $D$.

### Step 3. Convert the zero count into growth of the norm

At both $r=r_n$ and $r=r_{n+1}$, the norm of the interpolant is strictly smaller than $\|f\|_r^k$. The ultrametric inequality and multiplicativity of the Gauss norm give

$$
\|f\|_r^k=r^{|S_n|}\|G_n\|_r .
$$

Since $\|G_n\|_{r_{n+1}}\ge\|G_n\|_{r_n}$, dividing the two identities and taking logarithms yields

$$
\log M_{n+1}-\log M_n
\;\ge\;
\frac{|S_n|}{Kn}\log\frac{r_{n+1}}{r_n}
=\frac{(1-1/q)\log(1/b)}{K}\frac{|S_n|}{n\,d_n}.
$$

If the supremum over the selected points were strictly smaller than $M$, we could choose $\sup_{\bigcup A_n}|f|<c<t<M$. Choose $N$ with $M_N>t$. Set $S_n=A_n$ for every $n\ge N$. The sum on the left is at most $\log(M/M_N)$, whereas the sum on the right diverges. This contradiction proves the proposition. $\square$

## 4. Consequences and a finite estimate

### 4.1. Keeping only levels indexed by primes

Taking $A_n=H_n$ and adjoining the origin recovers Berger’s Theorem A. We can go further and retain the entire level whenever $n$ is prime, discarding all other levels. The criterion still holds because the sum of the reciprocals of the primes diverges.

For $P(X)=(1+X)^p-1$, the points of $H_n$ are exactly the primitive $p^n$th roots of unity shifted by $-1$. Thus the [analytic boundary formulation of the Fresnel–de Mathan theorem](https://perso.ens-lyon.fr/laurent.berger/articles/BDHOL.pdf#page=2) can be sharpened to

$$
\sup_{x\in D}|f(x)|
=\sup_{\ell\ \text{prime}}\ \sup_{\operatorname{ord}(\zeta)=p^\ell}|f(\zeta-1)|.
$$

Here the base $p$ stays fixed while the exponent $\ell$ varies. If we retain only levels $n=2^j$, the series in the criterion converges. This proof leaves open whether the conclusion still holds for that choice.

<a id="finite-bound"></a>

### 4.2. Bounding the proportion of small values over finitely many levels

Fix $0<c<t<\sup_D|f|$ and an integer $K>0$ with $(c/t)^K<b$. Write $B_n(c)=\{a\in H_n:|f(a)|\le c\}$ and $M_n=\|f\|_{r_n}$. For any $L\ge N\ge1$ with $M_N>t$, take $S_n=B_n(c)$ in Step 3 and sum to obtain

$$
\boxed{\displaystyle
\sum_{n=N}^{L}\frac{|B_n(c)|}{n\,d_n}
\le
\frac{K}{(1-1/q)\log(1/b)}
\log\frac{M_{L+1}}{M_N}.}
$$

**A calculation by hand.** Take $P(X)=(1+X)^3-1$ and suppose $\sup_D|f|\le1$ and $\|f\|_{3^{-1/2}}>4/5$. To find points with $|f(a)|>1/2$, take $c=1/2$, $t=4/5$, and $K=3$, since $(5/8)^3<1/3$. The first three levels contain $2$, $6$, and $18$ points, respectively. The weighted sum of the proportions of points with small values satisfies

$$
\sum_{n=1}^3\frac{|B_n(1/2)|}{n\,d_n}
<\frac{3\log(5/4)}{(2/3)\log 3}
\approx0.9140
<\frac12\left(1+\frac12+\frac13\right)=\frac{11}{12}.
$$

Thus **at one or more of the first three levels, over half the points satisfy $|f(a)|>1/2$**. This theoretical guarantee depends on the stated norm bounds. The argument leaves the level unspecified and does not establish optimal constants.

### 4.3. Testing several functions at the same point

Given finitely many nonzero bounded analytic functions $f_i$, choose a separate threshold $0<c_i<\sup_D|f_i|$ for each. Apply the preceding estimate to each function and let $L\to\infty$. For each function, the proportions of points with small values have a finite sum when weighted by $1/n$. The same remains true for the union of the finitely many sets of points where a test fails.

Consequently, if the candidate sets $A_n$ satisfy the divergence condition in §3, then infinitely many levels contain a single point $a\in A_n$ at which all the inequalities $|f_i(a)|>c_i$ hold simultaneously. Each function can have its own threshold. To test several positive integer powers of a root of unity, use the functions $f_i((1+X)^{j_i}-1)$ and choose thresholds according to the norms of the respective compositions.

## 5. What can be reused elsewhere?

The proof of the growth estimate in §3 uses the iteration law only to compute the radii and derivatives. This gives a way to test the method on other families of points.

Let $0<r_1<r_2<\cdots$ tend to $1$. At each level let $A_n$ be a finite set on $|x|=r_n$. Suppose there is a power series $Q_n$ with integral coefficients over $\mathbb C_p$ that vanishes on $A_n$ and satisfies $|Q_n'(a)|\ge\delta_n>0$ there. For fixed $0<c<t<\sup_D|f|$, choose integers $k_n>0$ with $(c/t)^{k_n}<\delta_n$. Then for $S_n=\{a\in A_n:|f(a)|\le c\}$ and $\|f\|_{r_n}>t$,

$$
\log\frac{\|f\|_{r_{n+1}}}{\|f\|_{r_n}}
\ge \frac{|S_n|}{k_n}\log\frac{r_{n+1}}{r_n}.
$$

Indeed, in Step 2 replace $P_n$ by $Q_n$ and $Kn$ by $k_n$. The interpolant has norm at most $c^{k_n}/\delta_n<t^{k_n}$, so Step 3 applies unchanged.

For instance, suppose $\delta_n\ge e^{-Cn}$ for some fixed $C>0$. For any $0<c<t$ we can take $k_n=Kn$ with $K>C/\log(t/c)$ an integer. By the same contradiction as in §3, $\bigcup_n A_n$ is an analytic boundary whenever

$$
\sum_{n\ge1}\frac{|A_n|}{n}\log\frac{r_{n+1}}{r_n}=\infty.
$$

For Berger’s iterates we may take $C=\log(1/b)$, and the condition reduces to the selection rule in §3.

### Questions for further work

| Direction | What the argument already provides | What remains to be done |
|---|---|---|
| Finding a common twist at finite precision | A lower bound for the norm at the starting radius and a global upper bound let us estimate how many levels we must search for a common point. | Derive these bounds uniformly from the arithmetic data, then compare the required orders of roots of unity with those in the existing lemma. |
| Sparser sets of points | We can delete points arbitrarily at each level provided the weighted sum of the retained proportions diverges. | Determine whether sparser subsequences of whole levels form analytic boundaries, or construct counterexamples. |
| Other families of points | The estimate above allows derivatives to vary within a level. | Find families where the minimum derivative gives a useful bound, or refine the estimate when a few derivatives are exceptionally small. |

**The first priority is to test the common twist at finite precision.** Use the same polynomials, thresholds, and initial norms to compare the upper bounds that the two proofs give for the number of levels to search. The present result tells us how to compute an upper bound. Whether it speeds up actual computations remains untested. Bounds on Selmer lengths, divisibility results for Hecke values, and other global arithmetic conclusions remain beyond the scope of this argument.
