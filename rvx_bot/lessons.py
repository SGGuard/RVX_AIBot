from dataclasses import dataclass


@dataclass(frozen=True)
class Question:
    text: str
    choices: tuple[str, str, str]
    explanation: str


@dataclass(frozen=True)
class LessonText:
    title: str
    explanation: str
    example: str
    questions: tuple[Question, ...]


@dataclass(frozen=True)
class Lesson:
    correct: tuple[int, ...]
    text: dict[str, LessonText]


# Keys and question order also identify saved progress.
LESSONS = {
    "crypto": Lesson((0, 1), {
        "ru": LessonText(
            "Что такое криптовалюта",
            "Криптовалюта — цифровой актив. В сетях вроде Bitcoin правила переводов проверяют участники сети. "
            "Чтобы перевести монеты со своего адреса, владелец подтверждает операцию цифровой подписью.",
            "Аня отправляет часть BTC Олегу. Сеть проверяет подпись и возможность потратить эти монеты.",
            (
                Question("Что такое BTC?", ("Цифровой актив", "Отдельное приложение", "Банковская карта"),
                         "BTC — цифровой актив сети Bitcoin. Кошельки и приложения помогают с ним работать."),
                Question("Кто проверяет перевод BTC?", ("Один банк", "Участники сети", "Только получатель"),
                         "Участники сети проверяют перевод по общим правилам, включая подпись и право потратить монеты."),
            ),
        ),
        "uk": LessonText(
            "Що таке криптовалюта",
            "Криптовалюта — цифровий актив. У мережах на кшталт Bitcoin правила переказів перевіряють учасники мережі. "
            "Щоб переказати монети зі своєї адреси, власник підтверджує операцію цифровим підписом.",
            "Анна надсилає частину BTC Олегові. Мережа перевіряє підпис і можливість витратити ці монети.",
            (
                Question("Що таке BTC?", ("Цифровий актив", "Окремий застосунок", "Банківська картка"),
                         "BTC — цифровий актив мережі Bitcoin. Гаманці й застосунки допомагають із ним працювати."),
                Question("Хто перевіряє переказ BTC?", ("Один банк", "Учасники мережі", "Лише одержувач"),
                         "Учасники мережі перевіряють переказ за спільними правилами, зокрема підпис і право витратити монети."),
            ),
        ),
        "en": LessonText(
            "What is cryptocurrency?",
            "A cryptocurrency is a digital asset. In networks such as Bitcoin, participants check transfers against "
            "shared rules. To spend coins from an address, the owner authorizes the transfer with a digital signature.",
            "Anna sends Oleg some BTC. The network checks the signature and whether the coins can be spent.",
            (
                Question("What is BTC?", ("A digital asset", "A standalone app", "A bank card"),
                         "BTC is the digital asset of the Bitcoin network. Wallets and apps help people use it."),
                Question("Who checks a BTC transfer?", ("One bank", "Network participants", "Only the recipient"),
                         "Network participants use common rules to check the signature and whether the coins can be spent."),
            ),
        ),
    }),
    "blockchain": Lesson((1, 2), {
        "ru": LessonText(
            "Как работает блокчейн",
            "Блокчейн — журнал записей, объединённых в блоки. Каждый блок содержит цифровой отпечаток "
            "предыдущего. Участники сети проверяют новые блоки и следуют общим правилам выбора истории.",
            "Как в тетради со связанными страницами: если изменить старую запись, её отпечаток перестанет совпадать со следующим блоком.",
            (
                Question("Что связывает соседние блоки?", ("Имя получателя", "Отпечаток предыдущего блока", "Курс монеты"),
                         "Цифровой отпечаток зависит от содержимого блока. Следующий блок хранит ссылку на этот отпечаток."),
                Question("Кто проверяет новый блок?", ("Только отправитель", "Только биржа", "Участники сети по общим правилам"),
                         "Участники проверяют блок по правилам сети. Сам факт появления блока ещё не делает его действительным."),
            ),
        ),
        "uk": LessonText(
            "Як працює блокчейн",
            "Блокчейн — журнал записів, об’єднаних у блоки. Кожен блок містить цифровий відбиток "
            "попереднього. Учасники мережі перевіряють нові блоки й дотримуються спільних правил вибору історії.",
            "Уяви зошит із пов’язаними сторінками: зміна старого запису призведе до невідповідності відбитка в наступному блоці.",
            (
                Question("Що пов’язує сусідні блоки?", ("Ім’я одержувача", "Відбиток попереднього блоку", "Курс монети"),
                         "Цифровий відбиток залежить від вмісту блоку. Наступний блок зберігає посилання на цей відбиток."),
                Question("Хто перевіряє новий блок?", ("Лише відправник", "Лише біржа", "Учасники мережі за спільними правилами"),
                         "Учасники перевіряють блок за правилами мережі. Сама поява блоку ще не робить його дійсним."),
            ),
        ),
        "en": LessonText(
            "How a blockchain works",
            "A blockchain groups records into blocks. Each block refers to a digital fingerprint of the previous one. "
            "Network participants validate new blocks and follow shared rules to agree on the history.",
            "Think of a notebook with linked pages. Changing an old entry changes its fingerprint, so the next block no longer matches it.",
            (
                Question("What links neighboring blocks?", ("The recipient’s name", "The previous block’s fingerprint", "The coin price"),
                         "A fingerprint depends on the block’s contents. The next block refers to that fingerprint."),
                Question("Who validates a new block?", ("Only the sender", "Only an exchange", "Participants using shared rules"),
                         "Participants check the block against the network’s rules. A newly proposed block is not automatically valid."),
            ),
        ),
    }),
    "wallets": Lesson((2, 0), {
        "ru": LessonText(
            "Кошельки, ключи и seed-фразы",
            "Некастодиальный кошелёк помогает управлять ключами. Приватный ключ подписывает операции, "
            "а seed-фраза в поддерживающем её кошельке восстанавливает ключи. Храни её в безопасном месте и никому не отправляй.",
            "Чтобы получить перевод, дай отправителю публичный адрес. Приватный ключ и seed-фраза для этого не нужны.",
            (
                Question("Что можно сообщить отправителю для перевода?", ("Seed-фразу", "Приватный ключ", "Публичный адрес"),
                         "Публичный адрес позволяет принять перевод. Приватный ключ и seed-фраза дают контроль над активами."),
                Question("Для чего нужна seed-фраза?", ("Для восстановления ключей", "Для снижения комиссии", "Для проверки курса"),
                         "Поддерживающий её кошелёк восстанавливает ключи из seed-фразы. Тот, кто её узнает, может восстановить их тоже."),
            ),
        ),
        "uk": LessonText(
            "Гаманці, ключі та seed-фрази",
            "Некастодіальний гаманець допомагає керувати ключами. Приватний ключ підписує операції, "
            "а seed-фраза в сумісному гаманці відновлює ключі. Зберігай її в безпечному місці й нікому не надсилай.",
            "Щоб отримати переказ, дай відправникові публічну адресу. Приватний ключ і seed-фраза для цього не потрібні.",
            (
                Question("Що можна передати відправникові для переказу?", ("Seed-фразу", "Приватний ключ", "Публічну адресу"),
                         "Публічна адреса дає змогу прийняти переказ. Приватний ключ і seed-фраза дають контроль над активами."),
                Question("Для чого потрібна seed-фраза?", ("Для відновлення ключів", "Для зниження комісії", "Для перевірки курсу"),
                         "Сумісний гаманець відновлює ключі зі seed-фрази. Той, хто її дізнається, також може їх відновити."),
            ),
        ),
        "en": LessonText(
            "Wallets, private keys and seed phrases",
            "A self-custody wallet helps you manage keys. A private key signs transactions, and a seed phrase "
            "can restore keys in a compatible wallet. Store it safely and keep it private.",
            "To receive a transfer, give the sender your public address. They do not need your private key or seed phrase.",
            (
                Question("What can you share with a sender?", ("Your seed phrase", "Your private key", "Your public address"),
                         "A public address lets you receive a transfer. The private key and seed phrase give control over the assets."),
                Question("What is a seed phrase for?", ("Restoring keys", "Reducing fees", "Checking market prices"),
                         "A compatible wallet can restore keys from the phrase. Anyone who obtains it can restore them too."),
            ),
        ),
    }),
    "transactions": Lesson((1, 0), {
        "ru": LessonText(
            "Транзакции, сети и комиссии",
            "Транзакция — подписанная операция в конкретной сети. Перед отправкой проверь сеть и адрес получателя. "
            "Сетевая комиссия оплачивает обработку операции и может меняться.",
            "Если получатель принимает токен только в сети Ethereum, похожий адрес в другой сети не означает, что депозит зачислится.",
            (
                Question("Что проверить перед отправкой?", ("Только сумму", "Сеть и адрес получателя", "Только название токена"),
                         "Один токен может быть доступен в нескольких сетях. Адрес и сеть должны соответствовать условиям получателя."),
                Question("Зачем нужна сетевая комиссия?", ("Для обработки операции", "Для гарантии прибыли", "Для отмены перевода"),
                         "Комиссия оплачивает обработку транзакции сетью. Она не даёт права отменить подтверждённый перевод."),
            ),
        ),
        "uk": LessonText(
            "Транзакції, мережі та комісії",
            "Транзакція — підписана операція в конкретній мережі. Перед надсиланням перевір мережу й адресу одержувача. "
            "Мережева комісія оплачує обробку операції та може змінюватися.",
            "Якщо одержувач приймає токен лише в мережі Ethereum, схожа адреса в іншій мережі не означає, що депозит зарахують.",
            (
                Question("Що перевірити перед надсиланням?", ("Лише суму", "Мережу й адресу одержувача", "Лише назву токена"),
                         "Один токен може бути доступний у кількох мережах. Адреса й мережа мають відповідати умовам одержувача."),
                Question("Навіщо потрібна мережева комісія?", ("Для обробки операції", "Для гарантії прибутку", "Для скасування переказу"),
                         "Комісія оплачує обробку транзакції мережею. Вона не дає права скасувати підтверджений переказ."),
            ),
        ),
        "en": LessonText(
            "Transactions, networks and fees",
            "A transaction is a signed action on a specific network. Before sending, check the network and the "
            "recipient’s address. The network charges a fee for processing the transaction, and that fee can vary.",
            "If a recipient accepts a token only on Ethereum, a similar address on another network does not guarantee the deposit will be credited.",
            (
                Question("What should you check before sending?", ("Only the amount", "The network and the recipient’s address", "Only the token name"),
                         "A token can be available on multiple networks. The address and network must match what the recipient supports."),
                Question("What is a network fee for?", ("Processing the transaction", "Guaranteeing a profit", "Reversing a transfer"),
                         "A fee pays for network processing. It does not grant the right to reverse a confirmed transfer."),
            ),
        ),
    }),
    "markets": Lesson((2, 1), {
        "ru": LessonText(
            "Цена, волатильность и риски",
            "Рыночная цена формируется в сделках покупателей и продавцов. Волатильность показывает, насколько сильно "
            "цена меняется. Рост в прошлом не гарантирует будущих доходов. Возможны частичная и полная потеря вложений.",
            "Цена условного токена упала со 100 до 75. Это снижение на 25%. Чтобы вернуться к 100, цене с уровня 75 нужно вырасти примерно на 33,3%.",
            (
                Question("Что означает высокая волатильность?", ("Прибыль гарантирована", "Цена всегда растёт", "Цена может резко меняться"),
                         "Волатильность описывает масштаб колебаний в обе стороны. Она не показывает направление будущего движения."),
                Question("Если цена упала со 100 до 75, каково снижение?", ("На 75%", "На 25%", "На 33,3%"),
                         "Разница равна 25, а исходная цена равна 100. Поэтому снижение составляет 25 ÷ 100 × 100% = 25%."),
            ),
        ),
        "uk": LessonText(
            "Ціна, волатильність і ризики",
            "Ринкова ціна формується в угодах покупців і продавців. Волатильність показує, наскільки сильно "
            "ціна змінюється. Зростання в минулому не гарантує майбутніх доходів. Можлива часткова або повна втрата вкладень.",
            "Ціна умовного токена впала зі 100 до 75. Це зниження на 25%. Щоб повернутися до 100, ціні з рівня 75 потрібно зрости приблизно на 33,3%.",
            (
                Question("Що означає висока волатильність?", ("Прибуток гарантовано", "Ціна завжди зростає", "Ціна може різко змінюватися"),
                         "Волатильність описує масштаб коливань у двох напрямках. Вона не вказує напрямок майбутнього руху."),
                Question("Якщо ціна впала зі 100 до 75, яке зниження?", ("На 75%", "На 25%", "На 33,3%"),
                         "Різниця дорівнює 25, а початкова ціна — 100. Тому зниження становить 25 ÷ 100 × 100% = 25%."),
            ),
        ),
        "en": LessonText(
            "Market price, volatility and risk",
            "Market prices form through trades between buyers and sellers. Volatility measures how much a price moves. "
            "Past gains do not guarantee future returns, and you can lose some or all of the money you put in.",
            "A hypothetical token falls from 100 to 75, a 25% drop. To get back to 100, it would need to rise about 33.3% from 75.",
            (
                Question("What does high volatility mean?", ("Profit is guaranteed", "The price always rises", "The price can change sharply"),
                         "Volatility describes the size of moves in either direction. It does not predict the next direction."),
                Question("How large is a fall from 100 to 75?", ("75%", "25%", "33.3%"),
                         "The difference is 25 and the starting price is 100, so the decline is 25 ÷ 100 × 100% = 25%."),
            ),
        ),
    }),
}
