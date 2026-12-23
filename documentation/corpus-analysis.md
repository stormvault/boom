# Analysis of the psychology visual diagram parts

This document analyzes the three interactive HTML visual diagram parts in [`../psychology/`](../psychology/). These files (`interactive_visual_im_<16hex>.html`) are concrete visual diagram part outputs of the tool, each pairing a self-contained interactive Luminous SVG module with two leading HTML comments (`<!-- Prompt: ... -->` and `<!-- Answer: ... -->`). The [`../psychology/`](../psychology/) directory remains untouched in Git as a read-only reference output set; `boom-drill` compiles both these reference diagram parts and newly generated `portable_v1` diagram parts into 4-section standalone visual HTML documents published under the [`../public/`](../public/) web root (such as [`../public/psychology/index.html`](../public/psychology/index.html)). The structural, rhetorical, and technical invariants documented here anchor the `boom-drill` framework specification in [`framework-architecture.md`](./framework-architecture.md).

## Visual diagram part inventory

The [`../psychology/`](../psychology/) directory contains three visual diagram part HTML files and no auxiliary assets or subdirectories.

| Lineage role | File | 16-hex ID | Total bytes | Lines | `<title>` | Prompt words | Answer words | Comment prefix bytes | Bespoke widget bytes | Identical boilerplate bytes | Diagram topology | Interactive state space |
| :--- | :--- | :--- | ---: | ---: | :--- | ---: | ---: | ---: | ---: | ---: | :--- | :--- |
| Root (depth 0) | [`interactive_visual_im_aaf30a58e9e55b7c.html`](../psychology/interactive_visual_im_aaf30a58e9e55b7c.html) | `aaf30a58e9e55b7c` | 205,785 | 3,904 | Maternal Relational Patterns to Adult Male Narcissistic Presentations | 17 | 1,294 | 9,109 | 41,996 | 154,680 (75.2%) | 3-stage weighted causal flow DAG (`5 -> 5 -> 3`, 21 cubic Bezier edges) | 32 input subsets x 13 inspectable nodes + 3 presets |
| Follow-up A (depth 1) | [`interactive_visual_im_c6a462a14546fbbd.html`](../psychology/interactive_visual_im_c6a462a14546fbbd.html) | `c6a462a14546fbbd` | 203,866 | 3,846 | Family-Triad System Simulator | 20 | 1,128 | 7,880 | 41,316 | 154,670 (75.9%) | Systemic interaction triad (Mother, Father, Son) + 4 outcome meters | 16 parent cells (4 x 4) x 3 inspectable edge pills + 3 presets |
| Follow-up B (depth 1/2) | [`interactive_visual_im_357e7709832db0ea.html`](../psychology/interactive_visual_im_357e7709832db0ea.html) | `357e7709832db0ea` | 200,561 | 3,617 | Narcissistic Ego Threat Bifurcation Diagram | 17 | 1,327 | 9,161 | 36,746 | 154,654 (77.1%) | Central-diamond dual-branch bifurcation flow (`1 -> 1 -> 2 x 4`) | 2 arenas x 4 triggers x 4 contrast stages (32 views) |

Four technical findings stand out across the corpus:

* All bespoke widget code is pure inline HTML, CSS, vanilla ES6 JavaScript, and inline SVG (`defs`, `marker`, `g`, `rect`, `path`, `line`, `text`). Even though the host Content Security Policy (CSP) allowlists nine external CDNs (including Chart.js, D3, Plotly, Tailwind, and Leaflet), none of the three diagrams load any external script or stylesheet. The only external network request in any file is an optional Google Fonts `@import` inside the host stylesheet.
* Between 75.2% and 77.1% of each file (154,478 bytes of payload plus ~200 bytes of surrounding tags and newlines) consists of eight host-injected blocks that are byte-for-byte identical across all three artifacts. Out of 88.8 KB in the injected `lumi-runtime` stylesheet, the bespoke widgets reference 28 short CSS custom properties (plus four `--lumi-sys-spacing--*` aliases) and 13 `.lumi-*` component classes.
* Opening these reference diagram parts (`legacy_luminous` flavor) directly in a desktop Linux browser exposes three layout bugs because their full Luminous runtime boilerplate assumes an auto-resizing parent iframe: `html, body` sets `overflow-y: hidden` (clipping vertical content), `background: transparent !important` washes out light-mode surface cards, and `.widget-container { max-width: 100% !important; }` overrides the intended `708px` layout width. Embedding them inside a compiled visual HTML document (`index.html`) or the loopback preview server resolves all three issues without modifying the diagram part files.
* Both follow-up prompts descend from explicit causal hooks planted in the root answer, and all three `Answer:` comments follow the same five-movement rhetorical structure.

## First two HTML comments catalog

Every file begins with two HTML comments immediately preceding `<!DOCTYPE html>`: the user prompt in Comment 1 and the full Markdown answer in Comment 2.

### Comment header grammar and serialization invariants

| File | Comment 1 lines and closing | Gap C1 to C2 | Comment 2 lines and closing | Gap C2 to `<!DOCTYPE html>` | Citation artifacts in Answer | `--` sequences inside comments |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| [`aaf30a58e9e55b7c`](../psychology/interactive_visual_im_aaf30a58e9e55b7c.html) | Lines 1-3 (`<!-- Prompt:\n` ... `\n  -->`) | `\n` | Lines 4-70 (`<!-- Answer:\n` ... `\n-->`) | `\n\n\n` (2 blank lines) | 17 stray backtick markers (`` `, ` ``, `` ` ``, `` `` ``) | C1: 0; C2: 1 (`---` rule) |
| [`c6a462a14546fbbd`](../psychology/interactive_visual_im_c6a462a14546fbbd.html) | Lines 1-3 (`<!-- Prompt:\n` ... `\n  -->`) | `\n` | Lines 4-58 (`<!-- Answer:\n` ... `  \n  -->`) | `\n` | 3 stray double-punctuation commas (`,.`) | C1: 0; C2: 2 (`---` rules) |
| [`357e7709832db0ea`](../psychology/interactive_visual_im_357e7709832db0ea.html) | Lines 1-3 (`<!-- Prompt:\n` ... `\n  -->`) | `\n` | Lines 4-80 (`<!-- Answer:\n` ... `\n     -->`) | `\n` | 0 | C1: 0; C2: 5 (2 `---` rules + 3 table dividers) |

These observations establish four concrete parser and serializer rules for `boom-drill`:

* Parsers must accept optional UTF-8 BOMs, CRLF or LF line endings, trailing whitespace before `-->`, and variable blank lines before `<!DOCTYPE html>` via `r"^\ufeff?\s*<!--\s*Prompt:\s*\r?\n?(.*?)\s*-->\s*<!--\s*Answer:\s*\r?\n?(.*?)\s*-->"` with `re.DOTALL`.
* Serializers emit deterministic whitespace: `<!-- Prompt:\n{prompt}\n-->\n<!-- Answer:\n{answer}\n-->\n<!DOCTYPE html>\n`.
* Under HTML5 comment parsing rules, Markdown `---` horizontal rules and `| --- |` table dividers are valid inside comments when not followed by `>` or `!>`. Literal `-->` or `--!>` inside prompt or answer text would close the HTML comment early and corrupt the file, so serializers must neutralize `-->` to `→` (U+2192) and `--!>` to `—!>` before writing.
* Web-export grounding removal left malformed punctuation in the root file (`` `, ` ``, `` `` ``) and Follow-up A (`,.`). Generation prompts and cleanup filters must strip these remnants while preserving genuine inline code spans.

### Root artifact: `interactive_visual_im_aaf30a58e9e55b7c.html`

Source file: [`../psychology/interactive_visual_im_aaf30a58e9e55b7c.html`](../psychology/interactive_visual_im_aaf30a58e9e55b7c.html) (205,785 bytes, 3,904 lines, title: `Maternal Relational Patterns to Adult Male Narcissistic Presentations`).

Exact Comment 1 (`Prompt`, lines 1-3):

````html
<!-- Prompt:
Extrapolate on the potential and/or known reasons narcissism is developed in men because of their mothers' characteristics.
  -->
````

Comment 2 (`Answer`, lines 4-70, 1,294 words) opens with a nine-year-old boy bringing home a second-place medal and scanning his mother's jaw and voice warmth. It organizes five maternal pathways under `## The Five Maternal Pathways` (Overvaluation Detached from Reality, Emotional Coldness/Invalidation/Conditional Regard, Overprotection and Micromanaged Autonomy, Enmeshment and Surrogate Partnering, Alternating Idealization and Devaluation), adds two synthesis sections (`## Why It Takes a Distinct Shape in Men` and `## Keeping the Causal Map Honest`), and closes after a single `---` rule with the diagram introduction and a guided toggle recipe naming **Overprotection**, **Coldness**, and **The Pedestal & The Ice**.

<details>
<summary>Verbatim Comment 2 (Answer, lines 4-70)</summary>

````html
<!-- Answer:
Picture a nine-year-old boy walking through the front door with a second-place medal hanging around his neck. Before he even decides whether he is proud of himself, his eyes lock onto his mother’s face. He reads the tightening at the corner of her jaw, the half-second pause before she speaks, the drop in warmth in her voice. In less than a breath, his nervous system runs a quiet calculation: *Am I still special to her right now, or did I just lose my place?*

That moment—repeated a thousand subtle ways across childhood—is where narcissism takes root. Contrary to popular shorthand, narcissism is not an excess of self-love. A narcissistic man rarely loves himself too much; he was trained early to treat his identity like a stage costume, inflated on the outside to guard an unanchored, easily bruised interior.

No parent creates a personality structure in isolation, yet early attachment with a primary caregiver sets a child’s emotional operating system. Across both clinical psychology and empirical parenting research, five maternal relational patterns consistently push a boy’s developing psyche toward narcissistic defenses.

## The Five Maternal Pathways

### 1. Overvaluation Detached from Reality (The Pedestal Trap)

Imagine growing up hearing that you are brighter, more gifted, and more deserving than every other boy in the room—not because you worked through friction, but simply because you exist as *her* son. Empirical research identifies remembered **maternal overvaluation** as a direct, reliable predictor of elevated grandiose narcissism, and also links it to vulnerable narcissistic traits `, `.

When a mother showers a son with sweeping, reality-detached praise, two opposing wires get soldered together:

* **Inflated entitlement:** He absorbs the baseline expectation that rules bend for him and admiration is owed upfront.
* **Terror of ordinary failure:** When your worth rests on being inherently superior rather than on effort, hitting a wall or hearing honest critique does not register as useful feedback—it registers as exposure `. Research shows children praised regardless of actual effort grow afraid of failing and lean on avoidance, defensiveness, or blame-shifting to protect their image `.

### 2. Emotional Coldness, Invalidation, and Conditional Regard (The "False Self")

Now turn down the warmth in the house. Picture a mother whose affection operates behind a paywall: she lights up when her son performs, achieves status, or reflects well on her, yet goes cold, dismissive, or withdrawn when he shows fear, weakness, or inconvenient needs.

Psychodynamic theorists—Donald Winnicott, Heinz Kohut, and Otto Kernberg—mapped what happens when a mother cannot reliably mirror a child’s authentic inner life `. The boy realizes his real self is bad currency. He locks it away and builds a polished **false self**—impressive, charismatic, bulletproof—engineered solely to earn approval. Empirical studies confirm that recollections of low maternal warmth, invalidation, and **psychological control** (such as guilt induction or love withdrawal) significantly correlate with both grandiose and vulnerable narcissism `, `. Most tellingly, when **overvaluation pairs with emotional coldness**, it resolves the core paradox of narcissism: she tells him he is destined for greatness while ensuring he never feels safe simply being human `, ``.

### 3. Overprotection and Micromanaged Autonomy (Hollowed Competence)

A mother does not need to be harsh to fracture her son’s self-concept; she only needs to clear every obstacle before his boots hit the ground. Studies comparing multiple parenting dimensions point to **overprotection**—hovering, rescuing, controlling choices—as a striking common denominator linked to *both* grandiose and vulnerable narcissism, even after accounting for warmth and overvaluation `, `.

Real confidence is forged through friction and recovery. When a mother intercepts every consequence and overrides age-appropriate independence, she starves her son of earned self-efficacy `. He walks into adulthood carrying an uneasy contradiction: he expects others to smooth his path, yet privately doubts his own ability to stand unaided—making him chronically dependent on external feedback and deeply brittle when his autonomy is tested `, ``.

### 4. Enmeshment and Surrogate Partnering (Covert Role Reversal)

This dynamic hits the mother-son relationship with a distinct weight. When a mother is emotionally lonely, unfulfilled in her adult relationships, or struggles with boundaries, she may unconsciously draft her son into the role of confidant, emotional regulator, or "little man of the house."

Clinicians describe this covert role reversal as **parentification** or **emotional enmeshment**. It locks the boy inside an exhausting double bind:

* **Inflated centrality:** He feels uniquely chosen—more attuned to his mother than any other man, burdened with the sense that her emotional stability depends on him.
* **Suffocated individuation:** Any step toward private boundaries, independent values, or outside romantic attachment triggers quiet guilt, martyrdom, or emotional frost.

As an adult man, that blueprint fractures intimacy. He may expect romantic partners to orbit his ego the way he orbited his mother’s moods—yet the instant a partner gets genuinely close, his nervous system reads closeness as engulfment, prompting emotional withdrawal, stonewalling, or subtle control.

### 5. Alternating Idealization and Devaluation (The Intermittent-Reward Home)

When a mother herself struggles with strong narcissistic traits or severe emotional volatility, love behaves like a rigged slot machine `. One evening, her son is the golden child—praised, paraded, fused with her pride. The next morning, a minor misstep triggers cold silence, shaming, or family scapegoating `.

Unpredictable reinforcement wires relentless hypervigilance. Research indicates that parenting practices often feed narcissism indirectly through heightened **childhood anxiety** and a compulsive **need for positive approval** ``. Raised on emotional whiplash, the boy stops asking *"What do I genuinely feel?"* and spends adulthood scanning every room asking *"How am I landing?"*

## Why It Takes a Distinct Shape in Men

None of these maternal dynamics happen exclusively to boys; empirical research shows coldness, overprotection, and psychological control foster narcissistic traits across both genders ``. So why does the resulting armor crystallize so visibly into overt narcissism in men?

Watch what happens the moment the boy steps past the front porch. Cultural scripts for masculinity reward the exact defenses his childhood built `, `. Boys are routinely discouraged from voicing grief, vulnerability, or longing for reassurance, while status-chasing, emotional detachment, dominance, and bravado draw applause. Where a daughter raised under identical conditions is often socialized to turn that shame inward—into hyper-empathy, people-pleasing, or vulnerable self-doubt ``—a son is handed a megaphone and told his swagger looks like strength. The survival habit he invented at the kitchen table gets reinforced in locker rooms, dating dynamics, and workplaces until the armor fuses to the bone.

## Keeping the Causal Map Honest

Precision matters here. Pinning narcissism solely on mothers repeats an old clinical blind spot—the mid-century reflex to blame mothers for every developmental wound. Contemporary evidence shows a wider, multi-factor system:

* **The father’s role:** Paternal overprotection, hostility, authoritarian control, and paternal overvaluation carry direct, measurable links to both grandiose and vulnerable narcissism in sons `, `, `. Equally important, **paternal care acts as a measurable protective buffer** against the effects of overvaluation `, ``—whereas an absent, passive, or emotionally checked-out father leaves the exact relational vacuum that allows maternal enmeshment to take root.
* **Temperament and biology:** Children enter the world with differing baselines of reward sensitivity, reactivity, and anxiety proneness, which continuously pull different reactions out of caregivers.
* **Peer and cultural amplification:** Early family dynamics load the spring; adult incentives decide how hard it stays coiled.

---

Use the interactive pathway explorer below to combine different maternal dynamics and trace how they route through childhood psychological adaptations into grandiose, vulnerable, or relationally ambivalent narcissistic patterns in adult men.

Try toggling **Overprotection** alongside **Coldness**, then switch to **The Pedestal & The Ice**. Notice how quickly the same underlying wound—never feeling safe simply being ordinary—splits into two very different adult masks: the loud, status-hungry man who cannot tolerate being questioned, and the quiet, hyper-defensive man who reads every neutral remark as an attack.
-->
````

</details>

### Follow-up A: `interactive_visual_im_c6a462a14546fbbd.html`

Source file: [`../psychology/interactive_visual_im_c6a462a14546fbbd.html`](../psychology/interactive_visual_im_c6a462a14546fbbd.html) (203,866 bytes, 3,846 lines, title: `Family-Triad System Simulator`).

Exact Comment 1 (`Prompt`, lines 1-3):

````html
<!-- Prompt:
How does a father's presence, absence, passivity, or own narcissism interact with maternal parenting styles in shaping narcissism in sons?
  -->
````

Comment 2 (`Answer`, lines 4-58, 1,128 words) opens with a ten-year-old boy seated between a moody mother and a mentally checked-out father. It structures four numbered `##` sections (The Engaged, Grounded Father; The Absent or Passive Father; The Narcissistic Father; When Mother and Father Collide), uses two `---` dividers to bracket the diagram introduction above the widget slot and the closing manipulation recipe below it, and references the exact UI control labels **Absent / Passive Enabler**, **Engaged & Grounded**, **Cold & Conditional**, and **Overvaluing**.

<details>
<summary>Verbatim Comment 2 (Answer, lines 4-58)</summary>

````html
<!-- Answer:
Picture a ten-year-old boy sitting at a kitchen table between two parents who barely look at each other. Across from him, his mother’s mood fills the room like humidity before a storm. To his left, his father stares quietly into a plate of food, already halfway out the door mentally.

Every family operates as a triangle, not a straight line. If a mother often sets the emotional climate inside the house, a father sets the structural walls around it. His stance decides whether the boy has an exit toward independent adulthood, a steady reality check to balance maternal distortion, or a relational vacuum that traps him inside his mother’s orbit.

Looking at mothers in isolation misses half the circuit. Depending on whether a father is grounded, absent, passive, or narcissistic himself, the exact same maternal style can produce a resilient young man—or lock in lifelong narcissistic armor.

## 1. The Engaged, Grounded Father: The Protective Third

Developmental clinicians often describe a healthy father’s role as the **"protective third."** In early childhood, a boy is naturally fused with his mother; a present, emotionally steady father gently pulls the boy outward into the wider world. With an engaged father in the room, both mother and son learn that the boy is allowed to hold his own independent perspective—not simply mirror hers.

Empirical research backs up this buffering effect:

* **Dampening maternal stress:** Low-stress, sensitive fathering significantly buffers children from the behavioral and emotional fallout of maternal distress or chronic maternal depression.
* **Defusing overvaluation:** Research shows that genuine **paternal care** acts as a protective buffer against overvaluation for both grandiose and vulnerable narcissistic traits. When a father pays real attention to who his son actually is—cheering effort while calmly enforcing reality and boundaries—maternal pedestals lose their toxic charge.

A grounded father gives his son a quiet, priceless message: *You don't have to be extraordinary to belong here, and you don't have to manage your mother's feelings to stay safe.*

## 2. The Absent or Passive Father: The Vacuum That Breeds Enmeshment

A father does not have to be cruel to accelerate narcissism in his son. Often, all it takes is disappearing—either physically through abandonment or emotionally through chronic workaholism, silence, and conflict avoidance.

When a father steps out of the marriage emotionally or refuses to stand up to a controlling, volatile, or narcissistic mother, three cascading shifts hit the boy:

1. **The empty chair gets filled by the son.** Without an adult partner meeting her emotional needs or holding firm relational boundaries, a lonely or enmeshing mother naturally drafts her son into the open seat—turning him into her confidant, emotional regulator, or surrogate partner. When fathers fail to help sons separate from their mothers, enmeshment deepens across the entire family system.
2. **Zero blueprint for boundaries.** Watching a passive father placate, retreat, or freeze during a mother's jabs teaches the boy a corrosive lesson: men do not hold boundaries against women; they either submit quietly or sneak around them.
3. **"Father-hunger" and overcompensation.** Psychoanalyst James Herzog coined the term **father-hunger** for the deep, unarticulated ache a boy carries when paternal nurturing and guidance are missing. Left unaddressed, that hunger tends to split into one of two narcissistic compensations:
* **Grandiose overcompensation:** Without a real model of quiet masculine competence, the boy invents a loud, theatrical caricature of dominance and superiority to hide the emptiness beneath.
* **Vulnerable resentment:** Conditioned to suppress his own needs to keep his mother calm while feeling unprotected by his father, he enters adulthood chronically ashamed, hyper-sensitive to slights, and quietly resentful—expecting romantic partners to eventually drain or control him the way his mother did,.



## 3. The Narcissistic Father: Trophy Projection and Avoidant Armor

When the father himself carries strong narcissistic traits, the mother-son dynamic stops being a vacuum and turns into a pressure cooker. Research highlights three distinct mechanisms through which paternal narcissism leaves its mark:

* **Overvaluation as legacy-building:** Both maternal and paternal narcissism correlate with higher narcissism in children, yet fathers’ narcissism is frequently transmitted through **paternal overvaluation**,. Rather than bonding with his son’s real temperament, the father treats the boy like a living brand extension—inflating him when he wins status, athletics, or prestige, and turning chilly the moment the boy looks ordinary.
* **The adolescent ambush:** Studies comparing parenting across life stages reveal a telling shift. Narcissistic fathers often pull back with low warmth during infancy and toddlerhood—when a dependent child offers zero ego reward—only to become **suddenly overinvolved and controlling during adolescence**, precisely when the boy’s achievements can reflect glory back onto the father or when the boy’s emerging autonomy threatens him.
* **Avoidant emotional wiring:** While maternal volatility tends to wire **anxious attachment** (compulsive mood-monitoring and desperate approval-seeking), paternal narcissism reliably pushes sons toward **avoidant attachment**. A boy who learns that bringing vulnerability to his father triggers mockery, impatience, or dismissal shuts down his own need for support and replaces intimacy with self-reliance and emotional detachment.

## 4. When Mother and Father Collide: The Dual-Parent Traps

The sharpest narcissistic trajectories rarely come from one parent acting alone; they emerge from the **chemical reaction** between both parents' styles.

* **The Pedestal & The Hammer (Enmeshing/Overvaluing Mother + Critical/Grandiose Father):** The boy gets whiplash between two opposite worlds. His father belittles his weaknesses or treats him as a rival; his mother compensates by idolizing him, sheltering him, and binding him tightly to her side. He walks into adulthood carrying an unstable split—secretly terrified of masculine inadequacy while simultaneously expecting women to soothe, adore, and protect his ego.
* **Dual Narcissism (No Safe Exit):** When *both* parents operate from conditional love, shaming, or volatility, the son has no safe harbor anywhere in the house. Meta-analytic research finds that combined parental narcissism produces the single strongest link to **disorganized attachment**—a painful loop where the child desperately craves closeness from the exact caregivers who destabilize or humiliate him. In these households, family scapegoating often drives high anxiety, depression, and brittle **vulnerable narcissism**, leaving the adult man oscillating erratically between clinging for validation and coldly pushing people away,.

---

Use this diagram to explore how different maternal patterns and paternal stances interact inside the family triangle—select a Mother style and a Father stance below to see how the relational forces either buffer the son toward grounded resilience or steer him toward grandiose, vulnerable, or disorganized narcissistic defenses.

---

Switch the Father stance from **Absent / Passive Enabler** to **Engaged & Grounded** while keeping the Mother on **Cold & Conditional** or **Overvaluing**. Notice how much weight one steady adult carries: a single grounded parent does not erase the wound of the other, yet he breaks the closed echo chamber—proving to the boy that his mother’s distorted mirror is not the only reflection of who he is.  
  -->
````

</details>

### Follow-up B: `interactive_visual_im_357e7709832db0ea.html`

Source file: [`../psychology/interactive_visual_im_357e7709832db0ea.html`](../psychology/interactive_visual_im_357e7709832db0ea.html) (200,561 bytes, 3,617 lines, title: `Narcissistic Ego Threat Bifurcation Diagram`).

Exact Comment 1 (`Prompt`, lines 1-3):

````html
<!-- Prompt:
Compare how grandiose narcissism and vulnerable (covert) narcissism show up differently in men's romantic and workplace relationships.
  -->
````

Comment 2 (`Answer`, lines 4-80, 1,327 words) opens with two men leaving an identical missed-promotion review, one masking the sting with loud bravado and the other withdrawing into passive martyrdom. It defines the shared antagonistic core (`## The Shared Core, Opposite Exhaust`), contrasts the two phenotypes across `## In Romantic Relationships` (4 `###` stages) and `## In the Workplace` (2 `###` stages), distills eight dimensions into `## Side-by-Side Behavioral Breakdown`, and frames the interactive widget between two `---` dividers referencing **Romantic** and **Workplace** before closing on the asymmetry in detection speed.

<details>
<summary>Verbatim Comment 2 (Answer, lines 4-80)</summary>

````html
<!-- Answer:
Watch two men walk out of the exact same performance review—both told they were passed over for a promotion they expected to win.

The first man leaves the office with his chin lifted a fraction too high. His laugh rings out a half-beat louder than usual in the hallway. Within ten minutes, he is leaning over a colleague’s desk explaining why the leadership team lacks vision, why the person who got the job only won because of politics, and why he is already being courted by bigger competitors. Every micro-signal broadcasts dominance to mask the burn.

The second man barely speaks. His shoulders drop half an inch, his voice thins, and he goes strangely polite. For the next three weeks, he stays late without being asked, sighs audibly when anyone walks past his desk, stops volunteering crucial context in meetings, and quietly leaks frustration to sympathetic coworkers. Nobody can point to a single outburst—yet the entire team starts walking on eggshells around his quiet heaviness.

Those two men look like opposites on the surface, yet they run on the exact same engine. Both carry the core wiring of narcissism: **a fragile sense of worth, quiet entitlement, and an overriding need for external validation to stay emotionally upright.** What separates **grandiose (overt)** narcissism from **vulnerable (covert)** narcissism is not the wound—it is the direction the armor points. Grandiose narcissism fires shame outward as superiority; vulnerable narcissism folds shame inward and weaponizes fragility.

## The Shared Core, Opposite Exhaust

In personality psychology, both presentations share an **antagonistic core**—entitlement, self-absorption, and low genuine empathy when their ego feels threatened. They diverge sharply on temperament and coping style:

* **Grandiose narcissism** pairs entitlement with high extraversion, low baseline anxiety, and approach-driven bravado. The operating script is: *"I am exceptional, and the room needs to recognize it."*
* **Vulnerable (covert) narcissism** pairs that exact same entitlement with high neuroticism, hypersensitivity, and chronic resentment. The operating script is: *"I am uniquely overlooked, and the room owes me repair."*

One crucial reality often gets missed in pop psychology: these are not always two different men. Many narcissistic men **oscillate**—wearing grandiose armor while status, money, or admiration is flowing, then dropping rapidly into vulnerable martyrdom the moment they suffer a loss, an injury, or public exposure.

## In Romantic Relationships

Intimate relationships strip away polished personas, which is where the divergence between these two styles becomes unmistakable.

### The Opening Hook

* **Grandiose men seduce through spectacle.** Early courtship feels cinematic—bold certainty, grand gestures, intense flattery, and rapid acceleration. He treats a partner like a prized extension of his status. Being chosen by him feels exhilarating because he projects the aura of a man who walks straight through walls.
* **Vulnerable men seduce through depth and wounds.** Instead of dazzling the room, he creates an instant feeling of sacred, hushed intimacy: *"Nobody has ever really understood me until you."* He shares selective vulnerabilities early, inviting his partner into the role of savior, confidante, and emotional anchor.

### Day-to-Day Control

* **Grandiose control is overt and territorial.** He sets the agenda, expects his schedule and preferences to come first, and subtly trains his partner to function as an appreciative audience. Warmth flows freely while she admires him; the air turns icy the moment she stops clapping or asks for unglamorous emotional labor.
* **Vulnerable control runs on guilt and invisible scorecards.** He rarely barks orders. Instead, he governs the household through mood—sulking when plans don't revolve around him, withdrawing affection without explaining why, or keeping a silent ledger of every favor he ever did so he can cash it in later as proof of his unappreciated sacrifice.

### When Held Accountable

* **Grandiose men counterattack.** Bring up a boundary or a hurt feeling and the conversation flips instantly into defense and offense—raising the volume, dissecting your tone instead of his behavior, rewriting the timeline, or dismissing you as overly dramatic.
* **Vulnerable men collapse.** Bring up the exact same hurt feeling and he folds into wounded self-pity: *"I guess I'm just a terrible partner and can't do anything right."* It looks like remorse, yet look closely at the behavioral result—within sixty seconds, his partner abandons her own grievance and scrambles to reassure *him*. Accountability vanishes behind a wall of fragility.

### Response to a Partner's Independence or Success

* **Grandiose men compete or co-opt.** If his partner wins big, he either treats her triumph as a reflection of his own sharp eye ("I taught her how to negotiate") or feels an immediate itch to top her story before the dinner check arrives.
* **Vulnerable men quietly deflate.** Her independent joy, thriving friendships, or career breakthrough registers in his nervous system as impending abandonment. Rather than celebrating cleanly, he develops a sudden bad mood, brings up an unrelated crisis, or subtly dims the moment until the spotlight returns to his distress.

## In the Workplace

Organizations reward visible confidence while struggling to diagnose quiet resentment, which lets both archetypes thrive in very different corners of the office.

### How They Climb and Position Themselves

* **Grandiose men shine in short bursts.** They crush job interviews, high-stakes pitches, sales rooms, and crisis moments where bold certainty is easily mistaken for deep competence. They gravitate toward high-visibility projects, loudly attach their names to team victories, and quietly distance themselves the moment a bet sours.
* **Vulnerable men operate in the undercurrent.** They rarely fight for the whiteboard. Instead, they often harbor a private conviction that they are the smartest, hardest-working person in the building—held back purely by unfair leadership or flashier peers. Rather than pitching aggressively, they cultivate 1-on-1 alliances where they position themselves as the beleaguered truth-teller surrounded by incompetence.

### Under Feedback and Pressure

* **Grandiose men deflect and intimidate.** Routine critiques from a manager or peer trigger visible irritation, smug eye-rolls, or immediate blame-shifting onto upstream teams, bad tooling, or "unrealistic specs." In leadership roles, they surround themselves with loyal flatterers and push out sharp operators who challenge their judgment.
* **Vulnerable men ruminate and passively stall.** A neutral comment on a document or code review lands like a personal indictment. They may nod politely in the meeting, then spend days stewing—withholding helpful information, dragging their feet on handoffs, subtly undermining the reviewer in side chats, or working ostentatious overtime to broadcast how unfairly burdened they are.

## Side-by-Side Behavioral Breakdown

| Dimension | Grandiose (Overt) Narcissism | Vulnerable (Covert) Narcissism |
| --- | --- | --- |
| **Core Fuel** | Entitlement + craving for admiration | Entitlement + craving for rescue/validation |
| **Emotional Baseline** | Loud confidence, irritation, boredom | Chronic shame, envy, quiet bitterness |
| **Opening Hook** | Charm, status, spectacle, bold certainty | Shared wounds, "misunderstood depth," flattery |
| **Primary Control Lever** | Dominance, charm-to-chill switches, intimidation | Guilt induction, sulking, passive silence, martyrdom |
| **Reaction to Criticism** | Overt anger, condescension, blame-shifting | Wounded collapse, defensiveness, hidden grudges |
| **Romantic Trap** | Partner becomes a trophy or audience | Partner becomes a full-time therapist/caretaker |
| **Workplace Signature** | Credit-hogging, reckless overconfidence, empire-building | Quiet sabotage, martyr overtime, back-channel resentment |
| **Tell-Tale Stress Marker** | Chest-puffing, volume spike, instant story-rewriting | Heavy sighs, sudden cold politeness, helpless deflation |

---

Explore how the exact same ego threat fractures into opposite behavioral loops across **Romantic** and **Workplace** arenas—switch contexts and select a trigger below to compare the hidden internal script, the observable move, and the relational trap each style sets:

---

Notice the asymmetry buried in that comparison. Grandiose narcissism usually announces itself with brass bands—people spot the arrogance early, even if charisma keeps them hooked for a while. Vulnerable narcissism wears the camouflage of humility and pain, which is precisely why it disarms empathetic partners and conscientious managers far longer: by the time you realize every conversation still revolves entirely around his comfort, you have already spent months apologizing for wounds you never caused.
     -->
````

</details>

## Five-movement rhetorical structure

All three `Answer:` comments range from 1,128 to 1,327 words, maintain a journalistic-clinical register, and move through the exact same five-part sequence.

| Movement | Structural role | Root (`aaf30a58e9e55b7c`) | Follow-up A (`c6a462a14546fbbd`) | Follow-up B (`357e7709832db0ea`) |
| :--- | :--- | :--- | :--- | :--- |
| 1. Concrete opening vignette and reframe | Second-person present scene (`Picture...` or `Watch...`) with physical micro-signals, followed by a refutation of a common myth and a thesis previewing the taxonomy. | Nine-year-old boy with a second-place medal reading his mother's jaw and pause; reframes narcissism as a stage costume rather than self-love. | Ten-year-old boy at a kitchen table between a moody mother and detached father; reframes the family as a triangle instead of a straight line. | Two men walking out of an identical missed-promotion review; reframes overt and covert styles as one engine pointing armor in opposite directions. |
| 2. Categorized mechanism headings | Numbered or domain-paired `##` and `###` headings with named metaphors, bold technical constructs, theorists or empirical hooks, and parallel contrasts. | `## The Five Maternal Pathways` with five `###` items (Pedestal Trap, "False Self", Hollowed Competence, Covert Role Reversal, Intermittent-Reward Home); cites Winnicott, Kohut, Kernberg. | Four numbered `##` stances (Protective Third, Vacuum That Breeds Enmeshment, Trophy Projection and Avoidant Armor, Dual-Parent Traps); cites Herzog (`father-hunger`) and meta-analyses. | `## The Shared Core, Opposite Exhaust` plus `## In Romantic Relationships` (4 `###` stages) and `## In the Workplace` (2 `###` stages) with paired bullets. |
| 3. Conceptual synthesis and boundary calibration | Pulls the parts into a whole-system view, checks against single-cause reductionism, or compresses mechanisms into a table while planting forward drill-down hooks. | `## Why It Takes a Distinct Shape in Men` (dating dynamics, workplaces, gender contrast) and `## Keeping the Causal Map Honest` (father's role, temperament, peer amplification). | Integrated into `## 4. When Mother and Father Collide` (`The Pedestal & The Hammer` and `Dual Narcissism` leading to disorganized attachment). | `## Side-by-Side Behavioral Breakdown` (8-row by 3-column comparison table covering core fuel through stress markers). |
| 4. Diagram introduction (`---` top delimiter) | Preceded by `---`. One imperative sentence naming the interactive controls and variables manipulated in the SVG widget. | Directs the reader to combine maternal dynamics and trace childhood adaptations into adult patterns. | Directs the reader to select a Mother style and Father stance inside the family triangle. | Directs the reader to switch between **Romantic** and **Workplace** arenas and pick a trigger. |
| 5. Guided interaction callout and takeaway | Gives a specific control sequence naming exact UI labels in bold, or a closing asymmetry insight starting with `Notice...`. Follow-ups A and B place a second `---` before this movement to mark the widget slot. | `Try toggling **Overprotection** alongside **Coldness**, then switch to **The Pedestal & The Ice**. Notice...` | `Switch the Father stance from **Absent / Passive Enabler** to **Engaged & Grounded** while keeping the Mother on **Cold & Conditional** or **Overvaluing**. Notice...` | `Notice the asymmetry buried in that comparison...` (contrasting brass-band grandiosity with camouflaged vulnerability). |

Two structural conventions from Movements 4 and 5 carry directly into `boom-drill`:

* Follow-ups A and B use a two-rule sandwich layout (`prose -> --- -> intro sentence -> [widget] -> --- -> guided callout`). Both the compiled 4-section visual HTML document (`boom_drill.html.document`) and the loopback preview server split on these `---` delimiters to present the opening prose, diagram bridge intro, embedded interactive diagram part, and guided interaction callout cleanly.
* Every bolded UI label in Movement 5 (`Overprotection`, `Coldness`, `The Pedestal & The Ice`, `Absent / Passive Enabler`, `Engaged & Grounded`, `Romantic`, `Workplace`) matches the actual text on buttons, presets, or tabs inside the HTML widget. `ArtifactValidator` checks this cross-reference automatically (`ANS_UI_LABEL_MATCH`).

## Causal drill-down lineage

Both follow-up diagrams grow directly out of specific caveats, terminal outputs, and behavioral arenas planted inside the root artifact.

```mermaid
flowchart TD
    Root["Root: aaf30a58e9e55b7c (Maternal Pathways -> 5 Adaptations -> 3 Adult Outcomes)"]
    HookA["Seeded Hook A: Keeping the Causal Map Honest (paternal care buffer, absent father vacuum, enmeshment)"]
    HookB["Seeded Hook B: Stage 3 Outcomes + L55/L69 (Grandiose vs Vulnerable masks in dating and workplaces)"]
    HookC["Unexplored Root Hooks (sons vs daughters socialization, temperament loop, clinical false-self repair)"]
    ChildA["Follow-up A: c6a462a14546fbbd (4 Maternal x 4 Paternal Family-Triad System Simulator)"]
    ChildB["Follow-up B: 357e7709832db0ea (Grandiose vs Vulnerable across Romantic and Workplace Arenas)"]
    Future["Natural Depth-2 Follow-ups (adolescent ambush, acute state oscillation, intergenerational parenting)"]

    Root --> HookA --> ChildA
    Root --> HookB --> ChildB
    ChildA -. "reinforces phenotype split and adult romantic patterns" .-> ChildB
    Root -.-> HookC -.-> Future
```

Exact construct continuity across the lineage:

* Root (`aaf30a58e9e55b7c`) to Follow-up A (`c6a462a14546fbbd`) promotes an external caveat bullet from `## Keeping the Causal Map Honest` (line 61) into a second orthogonal axis. Root's maternal axis (`Cold & Conditional`, `Overvaluing`, `Enmeshing / Volatile`, `Warm & Attuned`) crosses against four paternal stances (`Absent / Passive Enabler`, `Engaged & Grounded`, `Trophy-Driven`, `Grandiose Rival`), carrying forward constructs such as `Overvaluation`, `Enmeshment`, `Surrogate Partner`, `False Self`, `Grandiose`, `Vulnerable`, and evolving Root's preset `The Pedestal & The Ice` into the dual-parent collision `The Pedestal & The Hammer`.
* Root (`aaf30a58e9e55b7c`) and Follow-up A to Follow-up B (`357e7709832db0ea`) promote the terminal Stage 3 phenotype split (`Grandiose Narcissism` vs. `Vulnerable / Covert Narcissism`) and Root's named adult reinforcement arenas (`dating dynamics, and workplaces`, line 55) into a symmetrical bifurcation diagram. Follow-up A reinforces this branch via its `Grandiose Defenses` and `Vulnerable / Covert Defenses` meters.
* Follow-ups A and B plant clear Depth-2 hooks of their own: Follow-up A names the paternal `adolescent ambush` (line 41) and intergenerational `disorganized attachment` (line 49), while Follow-up B notes that many narcissistic men `oscillate` between grandiose and vulnerable states under acute status loss (line 20).

## Follow-up operators and link criteria

Generalizing from this lineage yields four drill-down operators that generate two to three high-specificity follow-up prompts after any diagram node.

| Operator | Graph operation on parent model | Corpus exemplar | Resulting diagram archetype |
| :--- | :--- | :--- | :--- |
| `moderator_expansion` | Promote a named caveat, buffer, or unmodeled actor into a second interacting axis ($X \times Y$). | Root (maternal patterns) -> Follow-up A (Mother x Father triad) | Systemic interaction triad or 2D state matrix |
| `phenotype_bifurcation` | Promote a terminal outcome split into parallel trajectories evaluated across concrete real-world arenas and triggers. | Root (Stage 3 outcomes + L55 arenas) -> Follow-up B (Grandiose vs. Vulnerable in Romantic and Workplace contexts) | Dual-branch bifurcation flow |
| `mediator_micro_zoom` | Expand an intermediate construct (such as `False Self`, `Enmeshment`, or `oscillate`) into its internal feedback loop or life-stage trajectory. | Seeded in Follow-up B L20 (grandiose-to-vulnerable oscillation) and Follow-up A L41 (infancy-to-adolescence shift) | Cyclic state machine or developmental timeline |
| `comparative_intervention` | Contrast the same mechanism across a boundary variable (such as gender socialization) or model targeted clinical/behavioral intervention levers. | Seeded in Root L55 (sons vs. daughters under identical maternal pathways) and false-self repair | Comparative split DAG or intervention lever simulator |

When a user writes a custom follow-up prompt instead of picking a suggested operator, four structural criteria separate a valid drill-down from an off-topic jump:

* Causal graph continuity requires the prompt to attach to at least one explicit pathway, mediator, moderator, caveat, arena, or outcome from the ancestor chain via one of the four operators.
* Mechanistic framing requires interacting variables, causal loops, contrasting behavioral trajectories, or intervention levers suited to an interactive state-space diagram rather than static trivia or biographical lists.
* Domain and construct integrity requires shared terms to operate inside the same causal domain rather than drifting through surface keyword overlap (for example, jumping from Follow-up B's `workplace` and `promotion` vignette to generic salary-negotiation tips).
* Scoped drill-down discipline requires deepening, comparing, or extending the thread's envelope rather than resetting into a broad encyclopedic survey.

## HTML, CSS, SVG, and JavaScript anatomy

### Filename convention and 13-part document skeleton

All three files follow the filename pattern `interactive_visual_im_<16hex>.html` (`^interactive_visual_im_[0-9a-f]{16}\.html$`). Inside each file, SHA-256 verification confirms that all eight host-injected blocks (parts 3, 5, 6, 7, 8, 10, 12, and 13) are byte-for-byte identical across the corpus.

```text
 1. <!-- Prompt: ... -->                           [Bespoke: 145-160 B]
 2. <!-- Answer: ... -->                           [Bespoke: 7.7-9.0 KB]
 3. <!DOCTYPE html>
    <meta data-bard-widget-csp="true" ...> (x2)    [Identical host block:  1,657 B | sha256:56521fbc923b]
 4. <html lang="en"><head>
 5. <script id="artifact-state-bridge">            [Identical host block: 12,343 B | sha256:5c9c95d8d092]
 6. <script id="lumi-chart-guard">                 [Identical host block:  2,819 B | sha256:99166198d98a]
 7. <style id="lumi-runtime">                      [Identical host block: 88,778 B | sha256:b9fa43b6afb6]
 8. <style id="lumi-surface-button-fallbacks">     [Identical host block:  6,582 B | sha256:4a37e83a1f94]
 9. <meta charset="UTF-8">
    <meta name="viewport" ...>
    <title>...</title>
    <style> /* bespoke widget CSS */ </style>      [Bespoke: 3.1-6.5 KB]
10. <script id="lumi-os-theme-init">               [Identical host block:  1,432 B | sha256:73d28ecada2e]
    </head>
11. <body>
      <div class="widget-container">...</div>
      <script> /* bespoke widget JS */ </script>   [Bespoke: 33.6-35.5 KB]
12. <script>/*luminous-slider-normalizer*/         [Identical host block:  1,106 B | sha256:bf5f5f0dea59]
13. <script id="lumi-a11y-normalizer">             [Identical host block: 39,761 B | sha256:4b4d8412698f]
    </body></html>
```

The eight identical host blocks sum to 154,478 bytes (~154.7 KB including wrapper newlines and tags), leaving 36.7-42.0 KB of bespoke widget code and 7.9-9.2 KB of Prompt and Answer comments.

### Content Security Policy and host script audit

Immediately after `<!DOCTYPE html>` and before `<html lang="en">`, the legacy host injects two `<meta data-bard-widget-csp="true">` tags (`Content-Security-Policy` followed by `x-dns-prefetch-control`). Placing `<meta>` before `<html>` is non-standard HTML5, and the legacy CSP allowlists nine external script CDNs (`gstatic`, `jsdelivr`, `cdnjs`, `unpkg`, `cdn.plot.ly`, `d3js.org`, `cdn.tailwindcss.com`, `esm.sh`, `ajax.googleapis.com`) plus Leaflet and TopoJSON image/connect hosts that none of the widgets use. Only the lockdown directives (`default-src 'none'`, `form-action 'none'`, `base-uri 'none'`, `object-src 'none'`, `child-src 'none'`, `frame-src 'none'`, `worker-src 'none'`), inline script/style, and optional Google Fonts hosts are relevant.

Auditing the five host-injected scripts shows why most of their 57.5 KB footprint is unnecessary for pure-SVG diagrams:

* `artifact-state-bridge` (12,343 bytes) creates a frozen `window.pageVault` object (`ready`, `load`, `save`, `remove`, `keys`, `onRestore`) with a 64 KiB payload ceiling (`MAX_BYTES = 65536`), JSON-serializability checks, a trusted-user-input write gate (`event.isTrusted` across 11 input events so initial hydration never echoes stale state), `100ms` postMessage throttling, and an 8-entry echo cache. When opened outside a parent iframe, however, it cannot persist across reloads. A 1.5 KB adapter preserves the exact `window.pageVault` interface while backing standalone views with namespaced `localStorage` and framed views with `postMessage`.
* `lumi-chart-guard` (2,819 bytes) proxies `window.Chart` to fix null `{x, y}` entries in Chart.js datasets. None of the SVG diagrams use Chart.js.
* `lumi-os-theme-init` (1,432 bytes) synchronizes `html[data-theme]` with `body.dark-mode`, follows `prefers-color-scheme: dark`, and listens for `APPLY_THEME` and `set-theme` parent `postMessage` events. A 0.8 KB equivalent preserves automatic OS dark mode and preview-shell theme toggles.
* `luminous-slider-normalizer` (1,106 bytes) updates `--progress` CSS variables on `<input type="range">`. None of the three widgets contain range inputs, so this helper is only needed conditionally.
* `lumi-a11y-normalizer` (39,761 bytes) injects a polite live region (`#lumi-chart-live`), adds roving-tabindex and Arrow/Home/End navigation, and patches Chart.js canvases, tables, and form rows. Because all three bespoke widgets already ship explicit ARIA roles, `aria-live="polite"` detail regions, roving `tabindex`, and keyboard listeners, static validation plus a 1.5 KB fallback helper replaces nearly 40 KB of host heuristics.

### CSS design tokens and component classes

Static extraction of all `var(--...)` references and `.lumi-*` class names inside the bespoke head and body sections confirms that the three diagrams depend on 28 short CSS custom properties (plus four canonical `--lumi-sys-spacing--{s,m,l,xl}` aliases referenced in `aaf30a58e9e55b7c.html`) and 13 `.lumi-*` component classes out of the 88,778-byte `lumi-runtime` stylesheet.

| Category | Token | Light value | Dark value (`[data-theme="dark"]` and OS dark) | Used in |
| :--- | :--- | :--- | :--- | :--- |
| Fonts | `--ff-sans` | `'Google Sans Flex', 'Google Sans Text', 'Google Sans', sans-serif` | Same | All 3 |
| Fonts | `--ff-mono` | `'Google Sans Code', 'Google Sans Mono', monospace` | Same | All 3 |
| Surfaces | `--surface` | `#fdfcfc` | `#0f0f0f` | Root, runtime |
| Surfaces | `--surface-dim` | `#f2f0f0` | `#141414` | All 3 |
| Surfaces | `--surface-bright` | `#ffffff` | `#1c1c1c` | All 3 |
| Surfaces | `--surface-container` | `#f2f0f0` | `#141414` | Follow-ups A, B |
| Surfaces | `--surface-container-high` | `#e6e6e6` | `#1c1c1c` | Follow-up B |
| Foregrounds | `--on-surface` | `#000000` | `#e0e0e0` | All 3 |
| Foregrounds | `--on-surface-variant` | `rgba(0, 0, 0, 0.62)` | `rgba(255, 255, 255, 0.55)` | All 3 |
| Foregrounds | `--on-surface-low` | `rgba(0, 0, 0, 0.08)` | `rgba(255, 255, 255, 0.12)` | All 3 |
| Accents and borders | `--primary` | `#3186ff` | `#9dd2ff` | All 3 |
| Accents and borders | `--accent-container` | `#dcf1ff` | `#192967` | All 3 |
| Accents and borders | `--error` | `#de2d29` | `#ff4c45` | Follow-up A |
| Accents and borders | `--outline` | `#727676` | `#9a9b9c` | All 3 |
| Accents and borders | `--stroke-default` | `#e3e3e3` | `#2d2f38` | Root, Follow-up A |
| Chart meters | `--chart-1`, `--chart-3`, `--chart-9`, `--chart-10` | `#2575fc`, `#228a49`, `#705ec2`, `#c84288` | `#9dd2ff`, `#50e389`, `#d9ceff`, `#ffa6d7` | Follow-up A |
| Spacing | `--spacing-xs`, `-s`, `-m`, `-l`, `-xl` (and `--lumi-sys-spacing--s`..`--xl`) | `4px`, `8px`, `12px`, `16px`, `20px` | Same | Root, Follow-up B |
| Radii | `--r-m`, `--r-l`, `--r-container`, `--r-full` | `16px`, `24px`, `40px`, `999px` | Same | Root, Follow-up B, controls |

The 13 `.lumi-*` component classes used across the corpus split into seven typography classes (`.lumi-headline-m`, `.lumi-headline-s`, `.lumi-body-m`, `.lumi-body-s`, `.lumi-body-s-emphasized`, `.lumi-caption`, `.lumi-code`) and six control classes (`.lumi-btn`, `.lumi-btn--tonal`, `.lumi-btn--small`, `.lumi-chip`, `.lumi-segmented-group`, `.lumi-segmented-btn`). Dark overrides are remapped directly on `:root` via `:root[data-theme="dark"]` and `@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) { ... } }` paired with `color-scheme: light | dark` and `@media (forced-colors: active)` high-contrast rules.

### Standalone Linux browser incompatibilities

Opening the raw legacy files directly with `xdg-open` in Firefox or Chromium triggers three rendering problems caused by host-iframe assumptions:

* Both `lumi-runtime` and the bespoke styles in Root and Follow-up A set `html, body { overflow-y: hidden; }`, which prevents double scrollbars inside an auto-resizing iframe but clips the bottom detail panels and locks vertical scrolling in a standalone tab.
* `lumi-runtime` and `lumi-surface-button-fallbacks` force `.widget-container { max-width: 100% !important; }`, nullifying the intended `708px` single-column container width on desktop monitors.
* Setting `--body-bg: transparent !important` leaves standalone light-mode tabs on default browser white (`#ffffff`), causing `--surface-bright` cards to blend into the background.

The framework resolves both cases cleanly: newly generated `portable_v1` visual diagram parts detect iframe embedding (`window.self !== window.top`) to apply scrollable `var(--surface)` `max-width: 708px` styling when standalone and transparent `overflow-y: hidden` styling when framed. Meanwhile, both the compiled visual HTML documents produced by `boom publish` (such as [`../public/psychology/index.html`](../public/psychology/index.html)) and the local loopback preview server host unmodified [`../psychology/`](../psychology/) visual diagram parts inside auto-resizing iframes that listen to `widget-resize` and forward `APPLY_THEME` and `set-theme`.

### SVG visual grammar, diagram topologies, state, and accessibility

All three widgets share five SVG invariants: strict three-layer z-order (non-interactive edges beneath enclosed label pills beneath clickable nodes), dotted neutral strokes (`stroke-dasharray="0 4"`, `stroke-linecap="round"`) with open chevron `<marker id="lumi-caret">` arrowheads, token-only SVG coloration (zero hardcoded hex values inside `<svg>`), dual sans/mono SVG typography guarded by `svg text { stroke: none; paint-order: fill; }`, and fixed integer `viewBox` dimensions rendered responsively at `width: 100%`.

| Topology | Corpus file | `viewBox` | Geometry and visual mechanics | Data model |
| :--- | :--- | :--- | :--- | :--- |
| Weighted causal flow DAG | [`aaf30a58e9e55b7c`](../psychology/interactive_visual_im_aaf30a58e9e55b7c.html) | `0 0 680 468` | 3 columns (`x=16, 250, 484`; width `180`), 21 cubic Bezier edges, `@keyframes flowDash` on active primary edges (disabled under `prefers-reduced-motion: reduce`), 1-hop hover isolation dimming unrelated nodes to `0.32` and edges to `0.12`. | `NODES` (13 nodes with mechanisms and 3 signals), `EDGES` (21 `{from, to, strength}` pairs), `PRESETS` (3 named input sets); additive propagation (`primary=2, secondary=1` into Stage 2; `1.0` / `0.45` into Stage 3). |
| Systemic interaction triad | [`c6a462a14546fbbd`](../psychology/interactive_visual_im_c6a462a14546fbbd.html) | `0 0 660 348` | 3 pill nodes (`204x80/84`, `rx=40`) for Mother, Father, and focal Son (`--accent-container`/`--primary`), orthogonal rounded vectors broken by 3 clickable enclosed label pills (`rx=12`), semantic edge colors (`--primary`, `--error`, `--on-surface`), plus 4 CSS percentage meters (`--chart-1/3/9/10`). | `MOTHER_META` (4) x `FATHER_META` (4) indexing a 16-cell `MATRIX` (`sonSub`, 3 edge notes, `scores[4]`, `mechanism`, `adult`) plus 3 named `PRESETS`. |
| Dual-branch bifurcation | [`357e7709832db0ea`](../psychology/interactive_visual_im_357e7709832db0ea.html) | `0 0 680 676` | Top Trigger pill (`440x64`, `rx=32`) into a focal rounded diamond (`--accent-container`/`--primary`), symmetrical elbow bus with 2 branch pills (`rx=10`), and 2 parallel 4-stage columns (`296x56`, `rx=28`) flanking a mono gutter (`01..04`); clicking either node selects the stage pair and triggers a `180ms` `.is-pulsing` edge transition. | `CATALOG` (`romantic[4]`, `workplace[4]`, each storing `shared_internal_threat` plus compact SVG strings and full prose for both branches) and `STAGE_META` (4 stages). |

Across all three scripts, state management and security follow one unidirectional pattern: a single serializable `state` object updates via `mutate -> syncControlsFromState() -> updateViz() -> saveUserState()`, persisting under `window.pageVault` key `'viz.state'` and validating every restored field against explicit allowlists (`VALID_INPUTS`, `NODES`, `MOTHER_META`, `FATHER_META`, `STAGE_META`, integer bounds `0..3`). Every runtime DOM update uses `.textContent`, `document.createElement` / `createElementNS`, and `replaceChildren(...)` with zero occurrences of `innerHTML`, `outerHTML`, `document.write`, or `eval`. Initial HTML is pre-populated so first paint is readable before JavaScript runs, and all widgets pair `<svg role="img" aria-label="...">`, `aria-live="polite"` detail regions, roving `tabindex`, Arrow-key traversal, and `Enter`/`Space` activation on clickable `<g role="button">` nodes.

## Reducing 154.5 KB of legacy boilerplate to the 12 KB Portable Luminous Runtime

Separating portable diagram primitives from host-specific boilerplate cuts the runtime overhead per artifact from ~154.5 KB down to ~12 KB (`portable_v1`), bringing complete self-contained artifacts from ~200-206 KB down to ~45-55 KB while retaining full parser and preview compatibility with the unmodified files in [`../psychology/`](../psychology/).

| Component | Category | Legacy corpus size | `portable_v1` disposition |
| :--- | :--- | ---: | :--- |
| `<!-- Prompt: ... -->` and `<!-- Answer: ... -->` header | Portable artifact contract | 7.9-9.2 KB | Keep canonical delimiters, add `-->` / `--!>` comment-safety sanitization, strip stray citation markers, and cross-check Movement 5 bold UI labels. |
| Core CSS tokens (28 short tokens + 4 spacing aliases) | Portable primitive | ~4 KB (of 88.8 KB) | Extract into `<style id="boom-lumi-tokens">` with light, `:root[data-theme="dark"]`, `prefers-color-scheme: dark`, `forced-colors: active`, and `svg text` stroke guards. |
| Core `.lumi-*` component classes (7 typography + 6 control) | Portable primitive | ~5 KB (of 88.8 KB) | Extract only the typography and control classes used by interactive diagrams. |
| Dual standalone and iframe layout rules | Portable enhancement | Not in legacy exports | Add `html:not(.is-embedded)` standalone scrolling (`overflow-y: auto`, `background: var(--surface)`, `max-width: 708px`) and `html.is-embedded` iframe mode plus `ResizeObserver` `widget-resize`. |
| `lumi-os-theme-init` | Portable primitive | 1.4 KB | Keep slimmed version (`boom-theme-init`, ~0.8 KB) for OS dark mode and `APPLY_THEME` / `set-theme` messages. |
| `artifact-state-bridge` (`window.pageVault`) | Portable adapter | 12.3 KB | Replace with 1.5 KB `boom-page-vault` keeping identical `window.pageVault` API backed by `localStorage` standalone and `postMessage` when embedded. |
| Bespoke inline HTML, CSS, SVG, and vanilla ES6 JS | Portable artifact payload | 36.7-42.0 KB | Generated by Gemini 4 Neon (`XHIGH`) under `ArtifactValidator` checks (zero external JS, zero `innerHTML`, token-only SVG colors, pre-populated HTML, allowlisted state hydration). |
| `<meta data-bard-widget-csp="true">` (pre-`<html>`, 9 CDNs) | Legacy host boilerplate | 1.7 KB | Replace with HTML5-valid `<head>` CSP scoped strictly to inline code and optional Google Fonts (or air-gapped `--offline-html`). |
| `lumi-chart-guard` | Legacy host boilerplate | 2.8 KB | Drop (unused by pure-SVG diagrams). |
| `luminous-slider-normalizer` | Legacy host boilerplate | 1.1 KB | Drop by default; inject conditionally (~0.5 KB) only when bespoke HTML includes `type="range"`. |
| `lumi-surface-button-fallbacks` | Legacy host boilerplate | 6.6 KB | Drop (superseded by unified `boom-lumi-tokens` and component rules). |
| `lumi-a11y-normalizer` | Legacy host boilerplate | 39.8 KB | Replace with static ARIA validation in `ArtifactValidator` plus a 1.5 KB `boom-a11y-helper` live region and keyboard fallback. |
| Unused `lumi-runtime` stylesheet rules | Legacy host boilerplate | ~75 KB | Drop (~85% reduction in runtime CSS weight). |

## Compiling diagram parts into 4-section HTML documents and `public/`

In `boom-drill`'s two-tier HTML output model, files matching `interactive_visual_im_<16hex>.html` (including the three files in [`../psychology/`](../psychology/) and newly generated `portable_v1` outputs) form Tier 1: individual interactive visual diagram parts. Tier 2 compiles one or more diagram parts into a standalone HTML5 publication (`index.html` or `--out <file>.html`) organized into four visual sections:

1. The topics of the prompts (`#section-topics`): visual topic atlas and exploration lineage tree showing root `aaf30a58e9e55b7c` branching into `c6a462a14546fbbd` and `357e7709832db0ea`.
2. The prompts (`#section-prompts`): structured prompt cards displaying each node's `<!-- Prompt: ... -->` text, lineage depth, and causal bridge context.
3. The answers (`#section-answers`): citation-cleaned Markdown from `<!-- Answer: ... -->` rendered safely through `markdown-it-py` (`html: False`, tables enabled) with mechanism headings, tables, diagram bridges, and guided callouts.
4. The diagrams (`#section-diagrams`): auto-resizing, theme-synced `<iframe class="diagram-frame">` cards embedding each visual diagram part in `linked` relative-file mode or self-contained single-file `srcdoc` mode.

Running `boom publish psychology/ --public-root public --collection psychology` leaves [`../psychology/`](../psychology/) untouched in Git while populating the repository's isolated web server public root [`../public/`](../public/): [`../public/index.html`](../public/index.html) catalogs published collections, [`../public/psychology/index.html`](../public/psychology/index.html) holds the compiled 4-section visual document, and [`../public/psychology/`](../public/psychology/) stores the three linked visual diagram parts beside it. Repository code and docs (`src/`, `tests/`, `docs/`, `pyproject.toml`, `.git/`) stay outside `public/`.
