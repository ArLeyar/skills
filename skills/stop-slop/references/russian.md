# Russian Text

Read this file when the text is in Russian. The phrase lists in `phrases.md` are English and do not transfer; the structures in `structures.md` do (binary contrasts, negative listing, staccato fragments, three-item lists, false agency).

Three English rules to drop for Russian:

- **"Kill all adverbs"** targets English `-ly` intensifiers. In Russian, cut the intensifier (`очень`, `действительно`, `абсолютно`, `максимально`, `крайне`, `по-настоящему`) and keep the adverb that carries a fact (`вчера`, `дважды`, `вручную`).
- **"No Wh- sentence starters"** has no Russian counterpart. `Когда`, `Если`, `Что` open ordinary Russian sentences.
- **"No passive voice"** becomes: name the actor where there is one. Impersonal and indefinite-personal sentences (`Мне сказали`, `Здесь не курят`) are normal Russian, not passives to fix. What to cut is the bureaucratic passive: `было принято решение` → `мы решили`, when the text says who decided.

## How to read the labels

- **strict** — the construction itself is the problem. A match is a finding.
- **by meaning** — look at what it carries first. The same words are fine when they hold a fact, and a finding when they decorate.

The "Slop vs. intentional rhetoric" test in `SKILL.md` applies under both labels: a contrast or a self-question that does work stays.

**A rewrite changes the wording, never the claim.** The figures, names and actors in the fixes below stand in for facts the author supplied. Do not invent a number, a history or an actor to make a sentence concrete, and keep the hedge (`может`, `иногда`, `часть`) when the claim is uncertain. No fact to put there: keep the plain general statement without the template, or ask the author.

## Calques from English

Constructions that are natural in English and read as translation in Russian.

| Label | Pattern | Fix |
|---|---|---|
| by meaning | `Это не просто X, это Y` | A finding when Y is vaguer than X: state the one concrete thing. `Это не просто инструмент, это способ изменить подход к работе` → `Инструмент экономит два часа в день на отчётах`. Fine when Y is a specific, stronger claim: `Это не просто задержка, это нарушение договора`. |
| strict | `Это не про X, это про Y` | Name the cause without the runway. `Это не про деньги, это про доверие` → `Клиент платит охотно, когда видит, за что`. |
| strict | `Когда X, это может привести к Y` | Drop the `это может привести к` link and name who does what; the `может` stays. `Когда команда меняет процесс на ходу, это может привести к путанице` → `Когда команда меняет процесс на ходу, люди могут перепутать задачи`. |
| by meaning | `Дело не в X, а в Y` / `Не в X, а в Y` | Same rule as "not X, it's Y" in `structures.md`: state Y. Fine when someone did claim X and the text answers them. |

## Padding in place of a plain verb

| Label | Pattern | Fix |
|---|---|---|
| strict | `выступает в роли`, `представляет собой`, `служит основой для`, `является ключевым элементом` | The plain statement. `Notion выступает в роли центра управления знаниями` → `В Notion лежит вся база знаний команды`. |
| strict | `осуществлять` or `производить` + a noun naming an action (`произвести оплату`, `осуществлять контроль`) | The verb itself: `оплатить`, `контролировать`. `Завод производит мебель` is literal production and stays. |
| strict | `в целях`, `в настоящее время`, `на сегодняшний день`, `данный` | `для` or `чтобы` with the phrase rebuilt around it (`в целях безопасности` → `для безопасности`), `сейчас`, `сегодня`, `этот`. |
| strict | `по сути`, `на самом деле`, `в действительности`, `если быть честным`, `главный вопрос в том, что` in front of an ordinary statement | Delete the opener, keep the statement. If nothing is left, the sentence had no content. |

## Announcing instead of saying

| Label | Pattern | Fix |
|---|---|---|
| by meaning | `Давайте разберёмся`, `Вот что нужно знать`, `Рассмотрим подробнее`, `Начнём с того, что` | Start with the content. A line that names the actual topic or audience is a frame, not an announcement, and stays. So does a short spoken bridge (`короче`, `немного предыстории`) followed at once by specifics. |
| strict | `Знакомо?`, `Готовы узнать больше?`, `Звучит знакомо?` | Delete. |
| strict | `Отличный вопрос!`, `Конечно!`, `Безусловно`, `Несомненно` as the first words of a reply, in front of the answer | Delete, begin with the answer. When the word is the answer (`Конечно, пришлю вечером` to a request), it stays, or becomes `Да`. |
| by meaning | Question answered by the next short sentence, inside a paragraph: `Зачем вести дневник? Чтобы успевать за собственной жизнью.` | Fold into one statement: `Дневник нужен, чтобы успевать за собственной жизнью`, or the author's own fact if there is one. A question used as a heading above three or more sentences of explanation is layout and stays. |

## Templates

| Label | Pattern | Fix |
|---|---|---|
| strict | Trouble, then an optimistic turn: `Несмотря на определённые трудности, результаты обнадёживают` | Both halves as the facts the author gave: `Сроки сорвали на две недели, клиентов удержали всех`. |
| strict | Paired ranges for scale: `от стартапов до корпораций, от локальных проектов до глобальных` | The count when the author has it (`12 стартапов и три банка`); otherwise one plain sentence that keeps every dimension: `Работаем со стартапами и корпорациями, над локальными и глобальными проектами`. A range goes only when it repeats another. |
| strict | Three synonyms for one thing in a paragraph: `клиент … заказчик … покупатель` | One term, repeated. Repetition is clearer than variety here. |
| by meaning | `не только X, но и Y`; a run of `Без X. Без Y. Без Z.` | Fine when X and Y are two different real things and removing the phrase loses a fact. A finding when Y restates X. |
| by meaning | Cinematic opening: `Воскресенье, десять вечера. Ты открываешь ноутбук…` | Open with what happened or what the text is for. Fine in a story the author is telling about a real evening. |

## Endings

| Label | Pattern | Fix |
|---|---|---|
| by meaning | Moral with no new information: `В конечном итоге всё сводится к одному`, `Таким образом, ключ к успеху — дисциплина` | Cut that sentence and keep the facts around it; the paragraph goes only when it holds nothing else. End on the concrete next step if there is one. A call to action (`напиши в личку`) and an invitation to reply (`а у вас как?`) are not morals and stay. |
| by meaning | A metaphor that appears only in the last sentence: `Проект превратился в маяк для всей индустрии` | End on a fact. If the metaphor can be deleted with no loss, it was decoration. |

## Transliteration

**strict.** A transliterated English term posing as a professional word (`воркфлоу`, `скаффолдинг`, `билдинг ин паблик`) reads as machine output. Write the English term in Latin script or use the Russian word, not the hybrid. Everyday slang used for emotion (`кринж`, `изи`, `рофл`) is living speech and stays.

## A check by absence

Every check above looks for something extra. This one looks for something missing. Spoken Russian leans on the particles `же`, `ведь`, `вот`, `-то` to carry the speaker's attitude, and machine text tends to have none, because they have no English counterpart to be translated from.

In a conversational text (a post, a message, a letter in the author's voice), 200-300 words without a single one is a reason to reread the passage. It is a supporting signal, never a verdict: density depends on the author and the genre, and a technical document has none legitimately. Do not count indefinite pronouns (`что-то`, `где-то`), `тот же`, `в то же время`. Do not insert particles to pass the check; add one only where the author would say it aloud.

## Not signs of machine text

Guillemets (`«»`), the letter `ё`, and the absence of typos are correct Russian. Leave them. Stripping them to sound human makes the text worse and fools no one.

---

The Russian catalogue draws on [mr-SuperNew/rustxt](https://github.com/mr-SuperNew/rustxt) (MIT), `references/anti-ai-patterns.md`: the calques, the absence check and the strict / by-meaning labels come from there, reworded and cut down to what this skill needs.
