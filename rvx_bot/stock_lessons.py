from .lessons import Lesson, LessonText, Question


STOCK_LESSONS = {
    "stock_shares": Lesson((1, 2), {
        "ru": LessonText(
            "Акции и дивиденды",
            "Акция представляет долю в компании. Её рыночная цена может расти и падать. Дивиденд — выплата "
            "акционерам по решению компании. Она может уменьшить или отменить выплату.",
            "Ты купил акцию за $50. Она стоит $47, а компания выплатила $2 на акцию. "
            "Если продать её сейчас, итог составит −$1 до налогов и комиссий.",
            (
                Question(
                    "Что представляет акция?", ("Заём компании", "Долю в компании", "Рыночный индекс"),
                    "Акция даёт долю в компании. При покупке облигации инвестор обычно становится кредитором.",
                ),
                Question(
                    "Компания выплатила дивиденды в прошлом году. Что это значит для следующей выплаты?",
                    ("Сумма обязательно вырастет", "Сумма останется той же", "Выплата может измениться или не состояться"),
                    "Прошлая выплата не гарантирует будущую. Компания отдельно принимает решение о каждом дивиденде.",
                ),
            ),
        ),
        "uk": LessonText(
            "Акції та дивіденди",
            "Акція представляє частку в компанії. Її ринкова ціна може зростати й падати. Дивіденд — виплата "
            "акціонерам за рішенням компанії. Вона може зменшити або скасувати виплату.",
            "Ти купив акцію за $50. Вона коштує $47, а компанія виплатила $2 на акцію. "
            "Якщо продати її зараз, результат становитиме −$1 до податків і комісій.",
            (
                Question(
                    "Що представляє акція?", ("Позику компанії", "Частку в компанії", "Ринковий індекс"),
                    "Акція дає частку в компанії. Купуючи облігацію, інвестор зазвичай стає кредитором.",
                ),
                Question(
                    "Компанія виплатила дивіденди торік. Що це означає для наступної виплати?",
                    ("Сума обов’язково зросте", "Сума залишиться такою самою", "Виплата може змінитися або не відбутися"),
                    "Минула виплата не гарантує майбутню. Компанія окремо ухвалює рішення про кожен дивіденд.",
                ),
            ),
        ),
        "en": LessonText(
            "Stocks and dividends",
            "A share represents part ownership of a company. Its market price can rise or fall. A dividend is a "
            "payment the company chooses to make to shareholders. It can reduce or skip the payment.",
            "You buy a share for $50. It now trades at $47 and pays a $2 dividend. "
            "If you sell now, your result is a $1 loss before taxes and fees.",
            (
                Question(
                    "What does a share represent?", ("A loan to the company", "Part ownership of the company", "A market index"),
                    "A share represents ownership. Buying a bond usually makes you a lender.",
                ),
                Question(
                    "A company paid dividends last year. What does that tell you about the next payment?",
                    ("It must be higher", "It must be the same", "It can change or be skipped"),
                    "Past dividends do not guarantee future payments. The company decides separately whether to declare each dividend.",
                ),
            ),
        ),
    }),
    "stock_indices": Lesson((2, 0), {
        "ru": LessonText(
            "Фондовые индексы",
            "Индекс — расчётный показатель группы акций, который нельзя купить напрямую. S&P 500 отслеживает 500 крупных компаний США. "
            "Nasdaq Composite охватывает широкий круг подходящих акций, торгующихся на Nasdaq. "
            "Dow Jones Industrial Average отслеживает 30 известных компаний США, причём больший вес имеют акции с более высокой ценой.",
            "Индекс вырос с 1 000 до 1 020 пунктов, то есть на 2%. Отдельные акции из его состава при этом могли упасть.",
            (
                Question(
                    "Что означает рост фондового индекса?", ("Каждая акция выросла", "Одна компания стала дороже",
                                                           "Расчётное значение группы выросло"),
                    "Индекс объединяет изменения компонентов с заданными весами. Отдельные акции могут двигаться в разные стороны.",
                ),
                Question(
                    "Какой индекс охватывает широкий круг акций, торгующихся на Nasdaq?",
                    ("Nasdaq Composite", "S&P 500", "Dow Jones Industrial Average"),
                    "Nasdaq Composite строится на листинге Nasdaq. У S&P 500 и Dow Jones другие правила отбора.",
                ),
            ),
        ),
        "uk": LessonText(
            "Фондові індекси",
            "Індекс — розрахунковий показник групи акцій, який не можна купити напряму. S&P 500 відстежує 500 великих компаній США. "
            "Nasdaq Composite охоплює широке коло акцій, що відповідають його критеріям і торгуються на Nasdaq. "
            "Dow Jones Industrial Average відстежує 30 відомих компаній США, причому більшу вагу мають акції з вищою ціною.",
            "Індекс зріс із 1 000 до 1 020 пунктів, тобто на 2%. Окремі акції з його складу при цьому могли впасти.",
            (
                Question(
                    "Що означає зростання фондового індексу?", ("Кожна акція зросла", "Одна компанія подорожчала",
                                                             "Розрахункове значення групи зросло"),
                    "Індекс об’єднує зміни компонентів із заданими вагами. Окремі акції можуть рухатися в різних напрямках.",
                ),
                Question(
                    "Який індекс охоплює широке коло акцій, що торгуються на Nasdaq?",
                    ("Nasdaq Composite", "S&P 500", "Dow Jones Industrial Average"),
                    "Nasdaq Composite ґрунтується на лістингу Nasdaq. S&P 500 і Dow Jones мають інші правила відбору.",
                ),
            ),
        ),
        "en": LessonText(
            "Stock market indices",
            "An index measures a group of stocks and cannot be bought directly. The S&P 500 tracks 500 large U.S. companies. "
            "The Nasdaq Composite covers a broad range of eligible Nasdaq-listed shares. The Dow Jones Industrial "
            "Average tracks 30 prominent U.S. companies and gives higher-priced shares more weight.",
            "An index rises from 1,000 to 1,020 points, a gain of 2%. Some of its individual stocks may still have fallen.",
            (
                Question(
                    "What does a rising index tell you?", ("Every stock rose", "One company gained value", "The group’s calculated level rose"),
                    "An index combines the movement of its components using set weights. Individual stocks can move in different directions.",
                ),
                Question(
                    "Which index covers a broad range of shares listed on Nasdaq?",
                    ("Nasdaq Composite", "S&P 500", "Dow Jones Industrial Average"),
                    "The Nasdaq Composite is based on Nasdaq listings. The S&P 500 and the Dow use different selection rules.",
                ),
            ),
        ),
    }),
    "stock_bonds": Lesson((0, 2), {
        "ru": LessonText(
            "Облигации",
            "Облигация — заём эмитенту. Номинал — сумма к погашению по условиям выпуска, купон — процентная выплата. "
            "Рыночная цена может отличаться от номинала. При одинаковых будущих выплатах более низкая цена покупки означает более высокую доходность к погашению.",
            "Номинал облигации — $1 000, фиксированный купон — $40 в год. При снижении цены с $1 000 до $950 купон остаётся $40, "
            "а доходность для нового покупателя растёт, если эмитент выполнит обязательства.",
            (
                Question(
                    "Что такое номинал облигации?",
                    ("Сумма к погашению по договору", "Цена последней сделки", "Ежегодный купон"),
                    "Номинал — сумма, которую эмитент обязуется вернуть при погашении. Цена сделки определяется рынком.",
                ),
                Question(
                    "Цена облигации снизилась. Что происходит с доходностью к погашению при прежних выплатах?",
                    ("Снижается", "Остаётся прежней", "Растёт"),
                    "Покупатель платит меньше за те же будущие выплаты. Фиксированный купон от изменения цены не меняется.",
                ),
            ),
        ),
        "uk": LessonText(
            "Облігації",
            "Облігація — позика емітенту. Номінал — сума до погашення за умовами випуску, купон — відсоткова виплата. "
            "Ринкова ціна може відрізнятися від номіналу. За однакових майбутніх виплат нижча ціна купівлі означає вищу дохідність до погашення.",
            "Номінал облігації — $1 000, фіксований купон — $40 на рік. За падіння ціни з $1 000 до $950 купон залишається $40, "
            "а дохідність для нового покупця зростає, якщо емітент виконає зобов’язання.",
            (
                Question(
                    "Що таке номінал облігації?",
                    ("Сума до погашення за договором", "Ціна останньої угоди", "Щорічний купон"),
                    "Номінал — сума, яку емітент зобов’язується повернути під час погашення. Ціну угоди визначає ринок.",
                ),
                Question(
                    "Ціна облігації знизилася. Що відбувається з дохідністю до погашення за незмінних виплат?",
                    ("Знижується", "Залишається незмінною", "Зростає"),
                    "Покупець платить менше за ті самі майбутні виплати. Фіксований купон від зміни ціни не змінюється.",
                ),
            ),
        ),
        "en": LessonText(
            "Bonds",
            "A bond is a loan to an issuer. Face value is what the issuer owes at maturity, and a coupon is an interest payment. "
            "The market price can differ from face value. For the same future payments, a lower purchase price means a higher yield to maturity.",
            "A bond has a $1,000 face value and pays a fixed $40 annual coupon. If the price falls from $1,000 to $950, the coupon "
            "stays at $40 and the yield to maturity rises for a new buyer, assuming the issuer makes its payments.",
            (
                Question(
                    "What is a bond’s face value?",
                    ("The principal due at maturity", "The last traded price", "The annual coupon"),
                    "Face value is what the issuer promises to repay at maturity. The market sets the trade price.",
                ),
                Question(
                    "A bond’s price falls. What happens to its yield to maturity if future payments stay the same?",
                    ("It falls", "It stays the same", "It rises"),
                    "The buyer pays less for the same future payments. A fixed coupon stays the same when the bond’s price changes.",
                ),
            ),
        ),
    }),
    "stock_etfs": Lesson((1, 0), {
        "ru": LessonText(
            "ETF и диверсификация",
            "ETF — фонд, доли которого торгуются на бирже. Он может держать корзину активов. Распределение вложений снижает "
            "зависимость от одной компании, но фонд может потерять в цене. Текущие расходы фонда уменьшают стоимость его активов.",
            "В условном ETF 50 акций с равными весами. Если одна упала на 20%, а остальные не изменились, вклад этой акции "
            "в результат фонда — около −0,4 процентного пункта до расходов.",
            (
                Question(
                    "Какой риск может уменьшить широкая корзина акций?",
                    ("Любое падение рынка", "Зависимость от одной компании", "Все валютные риски"),
                    "У одной компании меньший вес, но сразу несколько активов фонда могут упасть вместе.",
                ),
                Question(
                    "Как текущие расходы фонда влияют на результат инвестора?", ("Уменьшают его", "Гарантируют прибыль", "Не влияют"),
                    "Расходы покрываются из активов фонда и снижают результат по сравнению с той же корзиной без этих расходов.",
                ),
            ),
        ),
        "uk": LessonText(
            "ETF і диверсифікація",
            "ETF — фонд, частки якого торгуються на біржі. Він може тримати кошик активів. Розподіл вкладень зменшує "
            "залежність від однієї компанії, але фонд може втратити в ціні. Поточні витрати фонду зменшують вартість його активів.",
            "В умовному ETF 50 акцій з рівними вагами. Якщо одна впала на 20%, а решта не змінилися, внесок цієї акції "
            "в результат фонду — близько −0,4 відсоткового пункта до витрат.",
            (
                Question(
                    "Який ризик може зменшити широкий кошик акцій?",
                    ("Будь-яке падіння ринку", "Залежність від однієї компанії", "Усі валютні ризики"),
                    "Одна компанія має меншу вагу, але відразу кілька активів фонду можуть подешевшати разом.",
                ),
                Question(
                    "Як поточні витрати фонду впливають на результат інвестора?", ("Зменшують його", "Гарантують прибуток", "Не впливають"),
                    "Витрати покриваються з активів фонду й знижують результат порівняно з таким самим кошиком без цих витрат.",
                ),
            ),
        ),
        "en": LessonText(
            "ETFs and diversification",
            "An ETF is a fund whose shares trade on an exchange. It can hold a basket of assets. Spreading investments reduces "
            "dependence on any one company, but the fund can still lose value. Ongoing expenses reduce the fund’s assets.",
            "Imagine an ETF with 50 equally weighted stocks. If one drops 20% and the others stay flat, that stock contributes "
            "about −0.4 percentage points to the fund’s return before expenses.",
            (
                Question(
                    "Which risk can a broad basket of stocks reduce?",
                    ("Any market decline", "Dependence on one company", "All currency risk"),
                    "Each company has a smaller weight, but several of the fund’s holdings can still fall together.",
                ),
                Question(
                    "How do ongoing fund expenses affect an investor’s return?", ("They reduce it", "They guarantee a profit", "They have no effect"),
                    "The fund pays expenses from its assets, so the return is lower than the same basket would earn without those expenses.",
                ),
            ),
        ),
    }),
    "stock_macro": Lesson((2, 1), {
        "ru": LessonText(
            "Макроэкономика",
            "Инфляция — рост общего уровня цен. Ставка центробанка влияет на стоимость заимствований и рыночные ставки. "
            "Более высокие ставки могут повысить расходы компаний, снизить цены прежних облигаций с фиксированным купоном "
            "и ослабить спрос на риск, включая криптовалюты. Реакция зависит и от ожиданий рынка.",
            "Инфляция оказалась выше прогноза. Инвесторы могут ожидать, что ставки дольше останутся высокими. "
            "Доходности облигаций могут вырасти, а акции и криптовалюты отреагируют с учётом других новостей.",
            (
                Question(
                    "Прогнозирует ли повышение ставки падение цены конкретной акции или криптовалюты?",
                    ("Да, всегда", "Да, если известна величина повышения", "Нет, важны ожидания и другие факторы"),
                    "Решение могло уже учитываться в ценах. Прибыль компаний, спрос и другие новости тоже влияют на активы.",
                ),
                Question(
                    "Как рост рыночных ставок может повлиять на цену существующей облигации с фиксированным купоном?",
                    ("Обязательно повысит её", "Может снизить её", "Не может повлиять"),
                    "Если новые сопоставимые облигации предлагают более высокую доходность, старые могут подешеветь, чтобы стать конкурентоспособнее.",
                ),
            ),
        ),
        "uk": LessonText(
            "Макроекономіка",
            "Інфляція — зростання загального рівня цін. Ставка центробанку впливає на вартість запозичень і ринкові ставки. "
            "Вищі ставки можуть підвищити витрати компаній, знизити ціни наявних облігацій із фіксованим купоном "
            "і послабити попит на ризикові активи, зокрема криптовалюти. Реакція залежить і від очікувань ринку.",
            "Інфляція виявилася вищою за прогноз. Інвестори можуть очікувати, що ставки довше залишатимуться високими. "
            "Дохідність облігацій може зрости, а акції й криптовалюти відреагують з урахуванням інших новин.",
            (
                Question(
                    "Чи прогнозує підвищення ставки падіння ціни конкретної акції або криптовалюти?",
                    ("Так, завжди", "Так, якщо відома величина підвищення", "Ні, важливі очікування та інші чинники"),
                    "Рішення могло вже враховуватися в цінах. Прибутки компаній, попит та інші новини теж впливають на активи.",
                ),
                Question(
                    "Як зростання ринкових ставок може вплинути на ціну наявної облігації з фіксованим купоном?",
                    ("Обов’язково підвищить її", "Може знизити її", "Не може вплинути"),
                    "Якщо нові зіставні облігації пропонують вищу дохідність, старі можуть подешевшати, щоб стати привабливішими.",
                ),
            ),
        ),
        "en": LessonText(
            "Macroeconomics",
            "Inflation is a rise in the general price level. A central bank’s policy rate influences borrowing costs and market rates. "
            "Higher rates can raise company costs, lower existing fixed-rate bond prices, and dampen demand for riskier assets, "
            "including crypto. The reaction also depends on what markets expected.",
            "Inflation comes in above forecasts. Investors may expect rates to stay high for longer. "
            "Bond yields may rise, while stocks and crypto also respond to other news.",
            (
                Question(
                    "Does a rate increase predict a drop in a particular stock or cryptocurrency?",
                    ("Yes, always", "Yes, if the size of the increase is known", "No, expectations and other factors matter"),
                    "The decision may already be reflected in prices. Earnings, demand, and other news also influence assets.",
                ),
                Question(
                    "What can rising market rates do to the price of an existing fixed-rate bond?",
                    ("They always raise it", "They can lower it", "They cannot affect it"),
                    "When comparable new bonds offer higher yields, existing bonds may get cheaper to compete.",
                ),
            ),
        ),
    }),
}
