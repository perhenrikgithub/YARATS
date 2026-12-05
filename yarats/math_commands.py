r"""The commands a formula in a question may use (without the backslash), and the
environments \begin and \end may name.

The commands are those KaTeX 0.19.1 with mhchem knows (the editor's preview: every
command found in its source that it doesn't call undefined), and gensymb's units, which
yarats-irat.sty loads. Left out: what programs TeX or reaches outside the formula
(\def, \let, \expandafter, \newcommand, \char, \message, \href,
\includegraphics, \verb, ...); LaTeX has more of those (\input, \write, \csname,
\catcode, ...), and none of them is here either. A formula with any other command is
printed as plain text (latex_text.to_latex), so question text can't make pdflatex read
or write a file. \begin and \end are checked on their own: only the environments
below, which both KaTeX and amsmath have, and which work inside a formula.
"""

COMMANDS = frozenset("""
AA aa above acute alef alefsym aleph allowbreak Alpha alpha amalg And angl angle angln approx
approxcolon approxcoloncolon approxeq arccos arcctg arcsin arctan arctg arg argmax argmin ast asymp
atop backepsilon backprime backsim backsimeq backslash bar barwedge Bbb Bbbk bcancel because Beta
beta beth between bf bgroup Big big bigcap bigcirc bigcup Bigg bigg Biggl biggl Biggm biggm Biggr
biggr Bigl bigl Bigm bigm bigodot bigoplus bigotimes Bigr bigr bigsqcup bigstar bigtriangledown
bigtriangleup biguplus bigvee bigwedge binom blacklozenge blacksquare blacktriangle
blacktriangledown blacktriangleleft blacktriangleright blue blueA blueB blueC blueD blueE bm bmod
bold boldsymbol bot bowtie Box boxdot boxed boxminus boxplus boxtimes Bra bra brace brack Braket
braket breve bull bullet Bumpeq bumpeq c cal cancel Cap cap cdot cdotp cdots ce celsius centerdot
cfrac ch check checkmark Chi chi choose circ circeq circlearrowleft circlearrowright circledast
circledcirc circleddash circledR circledS clap clubs clubsuit cnums colon Colonapprox colonapprox
coloncolon coloncolonapprox coloncolonequals coloncolonminus coloncolonsim Coloneq coloneq Coloneqq
coloneqq colonequals colonminus Colonsim colonsim color colorbox complement Complex cong coprod
copyright cos cosec cosh cot cotg coth csc ctg cth Cup cup curlyeqprec curlyeqsucc curlyvee
curlywedge curvearrowleft curvearrowright dag Dagger dagger daleth Darr dArr darr dashleftarrow
dashrightarrow dashv dbinom dblcolon ddag ddagger ddddot dddot ddot ddots deg degree Delta delta det
dfrac diagdown diagup Diamond diamond diamonds diamondsuit digamma dim displaystyle div
divideontimes dot Doteq doteq doteqdot dotplus dots DOTSB dotsb dotsc DOTSI dotsi dotsm dotso DOTSX
dotsx doublebarwedge doublecap doublecup Downarrow downarrow downdownarrows downharpoonleft
downharpoonright egroup ell emph empty emptyset enskip enspace Epsilon epsilon eqcirc Eqcolon
eqcolon Eqqcolon eqqcolon eqsim eqslantgtr eqslantless equalscolon equalscoloncolon equiv Eta eta
eth exist exists exp fallingdotseq fbox fcolorbox Finv flat footnotesize forall frac frak frown Game
Gamma gamma gcd ge genfrac geq geqq geqslant gets gg ggg gggtr gimel gnapprox gneq gneqq gnsim goldA
goldB goldC goldD goldE grave gray grayA grayB grayC grayD grayE grayF grayG grayH grayI green
greenA greenB greenC greenD greenE gt gtrapprox gtrdot gtreqless gtreqqless gtrless gtrsim gvertneqq
H Harr hArr harr hat hbar hbox hdashline hearts heartsuit hline hom hookleftarrow hookrightarrow
hphantom hskip hslash hspace Huge huge iff iiint iint Im image imageof imath impliedby implies in
inf infin infty injlim int intercal intop Iota iota isin it jmath Join kaBlue kaGreen Kappa kappa
KaTeX ker kern Ket ket Lambda lambda land lang langle LARGE Large large Larr lArr larr LaTeX lBrace
lbrace lbrack lceil ldotp ldots le leadsto left Leftarrow leftarrow leftarrowtail leftharpoondown
leftharpoonup leftleftarrows Leftrightarrow leftrightarrow leftrightarrows leftrightharpoons
leftrightsquigarrow leftthreetimes leq leqq leqslant lessapprox lessdot lesseqgtr lesseqqgtr lessgtr
lesssim lfloor lg lgroup lhd lim liminf limits limsup ll llap llbracket llcorner Lleftarrow lll
llless lmoustache ln lnapprox lneq lneqq lnot lnsim log Longleftarrow longleftarrow
Longleftrightarrow longleftrightarrow longmapsto Longrightarrow longrightarrow looparrowleft
looparrowright lor lozenge lparen lq Lrarr lrArr lrarr lrcorner Lsh lt ltimes lVert lvert lvertneqq
maltese mapsfrom mapsto maroonA maroonB maroonC maroonD maroonE mathbb mathbf mathbin mathcal
mathchoice mathclap mathclose mathellipsis mathfrak mathinner mathit mathllap mathnormal mathop
mathopen mathord mathpunct mathreflectbox mathrel mathring mathrlap mathrm mathscr mathsf mathsfit
mathsterling mathstrut mathtt max measuredangle medspace mho micro mid middle min mintA mintB mintC
minuscolon minuscoloncolon minuso mkern mod models mp mskip Mu mu multimap N nabla natnums natural
ncong ne nearrow neg negmedspace negthickspace negthinspace neq newline nexists ngeq ngeqq ngeqslant
ngtr ni nLeftarrow nleftarrow nLeftrightarrow nleftrightarrow nleq nleqq nleqslant nless nmid
nobreak nobreakspace nolimits nonumber normalsize not notag notin notni nparallel nprec npreceq
nRightarrow nrightarrow nshortmid nshortparallel nsim nsubseteq nsubseteqq nsucc nsucceq nsupseteq
nsupseteqq ntriangleleft ntrianglelefteq ntriangleright ntrianglerighteq Nu nu nVDash nVdash nvDash
nvdash nwarrow odot ohm oiiint oiint oint Omega omega Omicron omicron ominus operatorname
operatornamewithlimits oplus orange ordinarycolon origof oslash otimes over overbrace overbracket
overgroup overleftarrow overleftharpoon overleftrightarrow overline overlinesegment Overrightarrow
overrightarrow overrightharpoon overset owns P parallel partial perp perthousand phantom phase Phi
phi Pi pi pink pitchfork plim plusmn pm pmb pmod pod pounds Pr prec precapprox preccurlyeq preceq
precnapprox precneqq precnsim precsim prime prod projlim propto Psi psi pu purple purpleA purpleB
purpleC purpleD purpleE qquad quad R r raisebox rang rangle Rarr rArr rarr ratio rBrace rbrace
rbrack rceil Re real Reals reals red redA redB redC redD redE reflectbox relax restriction rfloor
rgroup rhd Rho rho right Rightarrow rightarrow rightarrowtail rightharpoondown rightharpoonup
rightleftarrows rightleftharpoons rightrightarrows rightsquigarrow rightthreetimes risingdotseq rlap
rm rmoustache rparen rq rrbracket Rrightarrow Rsh rtimes rule rVert rvert S scriptscriptstyle
scriptsize scriptstyle sdot searrow sec sect Set set setminus sf sh sharp shortmid shortparallel
Sigma sigma sim simcolon simcoloncolon simeq sin sinh sixptsize small smallfrown smallint
smallsetminus smallsmile smash smile sout space spades spadesuit sphericalangle sqcap sqcup sqrt
sqsubset sqsubseteq sqsupset sqsupseteq square stackrel star sub sube Subset subset subseteq
subseteqq subsetneq subsetneqq substack succ succapprox succcurlyeq succeq succnapprox succneqq
succnsim succsim sum sup supe Supset supset supseteq supseteqq supsetneq supsetneqq surd swarrow tag
tan tanh Tau tau tbinom tealA tealB tealC tealD tealE TeX text textbf textcircled textcolor
textcopyright textit textmd textnormal textregistered textrm textsf textstyle texttt textup tfrac tg
th therefore Theta theta thetasym thickapprox thicksim thickspace thinspace tilde times tiny tmspace
to top triangle triangledown triangleleft trianglelefteq triangleq triangleright trianglerighteq
tripledash tt twoheadleftarrow twoheadrightarrow u Uarr uArr uarr ulcorner underbar underbrace
underbracket undergroup underleftarrow underleftrightarrow underline underlinesegment
underrightarrow underset unlhd unrhd Uparrow uparrow Updownarrow updownarrow upharpoonleft
upharpoonright uplus Upsilon upsilon upuparrows urcorner utilde v varDelta varepsilon varGamma
varinjlim varkappa varLambda varliminf varlimsup varnothing varOmega varPhi varphi varPi varpi
varprojlim varpropto varPsi varrho varSigma varsigma varsubsetneq varsubsetneqq varsupsetneq
varsupsetneqq varTheta vartheta vartriangle vartriangleleft vartriangleright varUpsilon varvdots
varXi vcentcolon vcenter Vdash vDash vdash vdots vec vee veebar Vert vert vphantom Vvdash wedge
weierp widecheck widehat widetilde wp wr xcancel xhookleftarrow xhookrightarrow Xi xi xLeftarrow
xleftarrow xleftequilibrium xleftharpoondown xleftharpoonup xLeftrightarrow xleftrightarrow
xleftrightharpoons xlongequal xmapsto xRightarrow xrightarrow xrightequilibrium xrightharpoondown
xrightharpoonup xrightleftarrows xrightleftharpoons xtofrom xtwoheadleftarrow xtwoheadrightarrow yen
Z Zeta zeta
""".split())

ENVIRONMENTS = frozenset("""
array matrix pmatrix bmatrix Bmatrix vmatrix Vmatrix smallmatrix subarray cases aligned alignedat
gathered split
""".split())
