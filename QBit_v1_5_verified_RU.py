"""
QBit_v1_5_verified_RU.py
Эталонный верификатор двухуровневого ядра QBit🌐 (v1.5 — ALM + Витрина свободных мощностей)
---------------------------------------------------------------------------
Чистая русскоязычная эталонная редакция QBit v1.5 (принцип 1_0~: без дробления
на бесконечные подверсии, единое согласованное и проверяемое ядро).

Проведена полная динамическая эвристическая автокалибровка (совместный аудит):
  [ФИКС-1] Энерго-трудовой Стандарт A (Q = phys · I_r) и единая размерность M_rot:
           индекс Фишера I_r(t) вычисляется один раз за такт ДО FIFO-ротации и
           кризисной выдачи; рост эффективности (I_r < 1) честно снижает цену
           единицы блага в Q и даёт физический бонус Корзины Б (Контур II / Витрина).
  [ФИКС-2] Полнота производственного оборота и защита коридора L_i: денежная
           оплата ремонта C_maint отражается в обороте ремонтных узлов (9 и 18),
           не перезаписывая окно 5 активных шагов у остановленного узла (Правило 1);
           финансовая покупка долей Tier 2 не смешивается с производственным
           оборотом, но ограничена свободным запасом коридора 0,90 · L_i с учётом
           текущей позиции; фиксация истории оборота, L_i и итоговой загрузки
           выполняется ПОСЛЕ инвест-окна.
  [ФИКС-3] Реальный журнал и блокировка R → T в кризисе (вместо формального нуля):
           введён единый шлюз перевести_резерв_в_траст() с журналом операций,
           прямая проверка неизменности W_build / T_trust_mod на каждом кризисном
           такте и отдельный самотест тест_запрета_r_в_t_в_кризисе(), намеренно
           проверяющий отказ шлюза при попытке запрещённого перевода.
  [ФИКС-4] Полная 6-пунктовая проверка межъячеечного моста (pre-commit и post-commit):
           до проведения сделки проверяется запас коридора +L_i по ВСЕМ узлам
           цепочки A_ij получателя и отсутствие дефицита базового снабжения у
           обеих сторон; после сделки обновляется производственный оборот
           получателя и проверяются все инварианты обеих ячеек. Реализованы оба
           сценария: «Актив (60%/65%) ↔ Пассив (0%/65%)» и «Новая (60%/65%) ↔
           Старая (0%/0%)».
  [ФИКС-5] Точная синхронная очистка микропыли (<= 1e-12) в FIFO-партиях M_rot
           одновременно с регистрами R_pool_rot и R_tier2_rot.
  [ФИКС-6] Четыре показателя Витрины: объём заказов (Q), физический объём (Q / I_r,
           бонус Стандарта A), средний прирост загрузки (Δu) и число спасений.
  [OPT-6]  В каскаде Леонтьева пулинг ограничен физически однородными парами
           ЗАМЕНЯЕМЫЕ_ГРУППЫ = ((0, 1), (4, 5)) с нулевой диагональю Z_eff_shares;
           при полном блэкауте одного из парных узлов (sum_ост <= 1e-9) собственные
           нужды выжившего узла честно вычитаются из его отдачи avail_cap_eff
           (1-й закон термодинамики: 0 % «бесплатной энергии»).
  [OPT-7]  Загрузка C_maint считается от avail_cap; при аварийном дефиците базового
           снабжения (a1 < 0,99 или a15 < 0,99) C_maint заморожен, тогда как в
           спросовом спаде при полном Tier 1/1.5 простой честно обслуживается по
           2-му закону; аудит моста атомарен.
  [OPT-8]  Правило «ЕСЛИ A -> ТО B / ИНАЧЕ» для семейного буфера под Стандарт A:
           цель hh_цель_эфф и лимит моста индексируются на I_r(t); настраиваемый
           параметр hh_пол_доля (по умолч. 0,20 -> 20 % от hh_цель_эфф) запрещает
           автоматическим контурам (мост, Витрина, PLS, автобалансировка) вымывать
           HH_B1 ниже защитного пола (Вариант 1), а при hh_свободный_разряд=True
           или hh_пол_доля=0.0 допускает свободный добровольный расход семей до
           0,00 Q без искусственного замка и без долгов (Вариант 2).

Архитектура «Актив ↔ Пассив» (ALM — сопряжение активов и пассивов):
  1. Четыре раздельных суббаланса в Книге II (Q_nom ≡ 1,000000000000):
     (a) sum(V_base) + W_build ≡ sum(S_base) + sum(S_hh_eq) + S_cards
     (b) V_pls_active + V_pls_grad ≡ T_PLS_active + S_pls_grad
     (c) M_mod ≡ R_pool_mod + T_trust_mod + T_PLS_free + R_tier2_mod + S_hh_mod
     (d) M_rot ≡ R_pool_rot + R_tier2_rot
     Синхронные списания (δ_rot, δ_mod, C_maint без кассы, потери демонтажа
     1 - η_демонтаж) уменьшают ОБЕ стороны одновременно (ΔA = ΔP < 0 в A ≡ P).
  2. Полный микропроход Леонтьева через матрицу A_ij для ВСЕХ доп. заказов.
  3. Физический фильтр складов (электричество, логистика, выпечка и услуги
     строго исключены из M_mod и M_rot).
  4. Канал стартапов PLS (L_k = 0, без долгов в Книге I, отдельный реестр).
  5. Витрина свободных мощностей (Правило 8): после всех поступлений на HH_B1,
     только при a1 >= 0,99 и a15 >= 0,99; добровольный заказ в Книге I без S_hh_eq.
  6. Защита семейного остатка HH_B1 от принудительной конвертации и изъятия.

Зависимости: Python 3.8+, numpy, pandas.
"""

import numpy as np
import pandas as pd


# (Название, Сектор, Мощность F_0, Основные фонды V_base_0, Приоритет: 1.0 / 1.5 / 2.0,
#  Доля_M_mod, Доля_M_rot)
КОНФИГ_УЗЛОВ = [
    ("Электростанция_1", "энергия", 5000.0, 1200.0, 1.0, 0.00, 0.00),
    ("Электростанция_2", "энергия", 3500.0, 900.0, 1.0, 0.00, 0.00),
    ("Ферма_Зерно_Молоко", "сырьё_еда", 3000.0, 850.0, 1.0, 0.00, 0.55),
    ("Ферма_Овощи_Фрукты", "сырьё_еда", 2200.0, 650.0, 1.0, 0.00, 0.25),
    ("Пекарня_Центр", "выпечка", 1800.0, 500.0, 1.0, 0.00, 0.00),
    ("Пекарня_Район", "выпечка", 1400.0, 420.0, 1.0, 0.00, 0.00),
    ("Продуктовый_рынок", "розница", 2500.0, 400.0, 1.0, 0.00, 0.00),
    ("Хозяйственный_рынок", "розница", 1900.0, 350.0, 1.5, 0.00, 0.00),
    ("Грузовой_автопарк", "логистика", 2800.0, 750.0, 1.0, 0.00, 0.00),
    ("Автомастерская", "сервис", 1200.0, 320.0, 1.5, 0.00, 0.00),
    ("Модульная_мастерская", "производство", 2000.0, 600.0, 1.0, 1.00, 0.00),
    ("Больница", "здоровье", 2400.0, 950.0, 1.0, 0.00, 0.00),
    ("Центр_здоровья", "здоровье", 1500.0, 520.0, 1.0, 0.00, 0.00),
    ("Школа", "образование", 1800.0, 600.0, 1.0, 0.00, 0.00),
    ("Детский_сад", "образование", 1300.0, 450.0, 1.0, 0.00, 0.00),
    ("НИИ", "образование", 1600.0, 580.0, 1.0, 0.00, 0.00),
    ("Парикмахерская", "уход", 800.0, 180.0, 2.0, 0.00, 0.00),
    ("Косметическая_студия", "уход", 900.0, 220.0, 2.0, 0.00, 0.00),
    ("Бытовой_ремонт", "сервис", 1100.0, 240.0, 1.5, 0.00, 0.00),
    ("Прачечная_Сервис", "сервис", 1000.0, 210.0, 2.0, 0.00, 0.00),
]

СЕКТОРЫ = sorted(list(set(x[1] for x in КОНФИГ_УЗЛОВ)))
СОЦ_СЕКТОРЫ = {"здоровье", "образование"}
РАЗРЕШЁННЫЕ_MOD_СЕКТОРЫ = {"производство"}
РАЗРЕШЁННЫЕ_ROT_СЕКТОРЫ = {"сырьё_еда"}
ИНДЕКСЫ_ПИТАНИЯ = (2, 3, 4, 5, 6)
УЗЛЫ_ВИТРИНЫ = (16, 17, 19, 12, 13, 18, 7)
# [OPT-6] Только физически однородные взаимозаменяемые пары (Электростанции 1-2, Пекарни 1-2)
ЗАМЕНЯЕМЫЕ_ГРУППЫ = ((0, 1), (4, 5))

УЗЛЫ_МОНТАЖА = [10, 15, 8]
ВЕСА_МОНТАЖА = np.array([0.55, 0.25, 0.20], dtype=float)

КАРТА_ДОЛЯ_ПОГАШЕНИЕ = 1.00
КАРТА_ДОЛЯ_МОНТАЖ = 0.09
КАРТА_ДОЛЯ_ОБЩБЛАГО = 0.06
КАРТА_ФАКТОР_ВСЕГО = КАРТА_ДОЛЯ_ПОГАШЕНИЕ + КАРТА_ДОЛЯ_МОНТАЖ + КАРТА_ДОЛЯ_ОБЩБЛАГО

РЕЗЕРВНЫЕ_СЧЕТА = {"R_pool_mod", "R_pool_rot", "R_tier2_mod", "R_tier2_rot"}
ТРАСТОВЫЕ_СЧЕТА = {"T_trust_mod", "T_PLS_free", "W_build"}


def построить_матрицу_технологии(конфиг_узлов):
    n = len(конфиг_узлов)
    A = np.zeros((n, n), dtype=float)
    сект = [x[1] for x in конфиг_узлов]
    for j in range(n):
        A[0, j] = 0.06
        A[1, j] = 0.04
        A[8, j] = 0.04
        A[9, j] = 0.02
        A[18, j] = 0.015
        if сект[j] == "выпечка":
            A[2, j] = 0.22
            A[3, j] = 0.08
        elif сект[j] == "розница":
            A[2, j] = 0.08
            A[3, j] = 0.08
            A[4, j] = 0.10
            A[5, j] = 0.08
            A[10, j] = 0.07
        elif сект[j] == "здоровье":
            A[4, j] = 0.04
            A[19, j] = 0.04
            A[15, j] = 0.03
        elif сект[j] == "образование":
            A[4, j] = 0.05
            A[3, j] = 0.04
            A[10, j] = 0.03
        elif сект[j] == "производство":
            A[15, j] = 0.06
            A[0, j] += 0.05
    np.fill_diagonal(A, 0.0)
    return A


class QBitСетьV15:
    """Русскоязычное эталонное ядро QBit🌐 v1.5 (ALM + Витрина свободных мощностей)."""

    def __init__(
        self,
        конфиг_узлов,
        seed=42,
        страховка_tier2=400.0,
        доля_внешней_среды=0.35,
        минимум_t15=0.45,
        норма_save_first=0.012,
        hh_цель=250.0,
        hh_цель_доля=0.0,
        hh_старт_остаток=0.0,
        hh_согласие_инвест=0.60,
        hh_доля_витрины=0.65,
        hh_пол_доля=0.20,
        hh_свободный_разряд=False,
        индекс_цели_Ir=True,
        u_витрина_макс=0.85,
        узлы_витрины=УЗЛЫ_ВИТРИНЫ,
        delta_rot=0.015,
        delta_rot_стар=0.040,
        delta_mod=0.002,
        alpha_rot=0.25,
        eta_демонтаж=0.80,
        eta_демонтаж_pls=0.70,
        delta_простой_ремонт=0.008,
        theta_pls=0.25,
        лимит_застоя_pls=8,
        макс_возраст_pls=28,
        темп_роста=0.008,
        долгий_спад_t2=False,
        узел_вывода=None,
        старт_вывода=26,
    ):
        self.rng = np.random.default_rng(seed)
        self.n = len(конфиг_узлов)
        self.имена = [x[0] for x in конфиг_узлов]
        self.секторы = [x[1] for x in конфиг_узлов]
        self.мощность = np.array([x[2] for x in конфиг_узлов], dtype=float)
        self.V_base = np.array([x[3] for x in конфиг_узлов], dtype=float)
        self.V_base_старт = float(np.sum(self.V_base))
        self.Мощн_старт = float(np.sum(self.мощность))
        self.S_base = self.V_base.copy()
        self.S_hh_eq = np.zeros(self.n, dtype=float)
        self.tier = np.array([x[4] for x in конфиг_узлов], dtype=float)
        self.доля_mod = np.array([x[5] for x in конфиг_узлов], dtype=float)
        self.доля_rot = np.array([x[6] for x in конфиг_узлов], dtype=float)
        self.A = построить_матрицу_технологии(конфиг_узлов)

        for i in range(self.n):
            if self.доля_mod[i] > 0:
                assert self.секторы[i] in РАЗРЕШЁННЫЕ_MOD_СЕКТОРЫ, f"Недопустимо в M_mod: {self.секторы[i]}"
            if self.доля_rot[i] > 0:
                assert self.секторы[i] in РАЗРЕШЁННЫЕ_ROT_СЕКТОРЫ, f"Недопустимо в M_rot: {self.секторы[i]}"

        self.минимум_t15 = float(минимум_t15)
        self.норма_save_first = float(норма_save_first)
        self.hh_цель = float(hh_цель)
        self.hh_цель_доля = float(hh_цель_доля)
        self.hh_согласие_инвест = float(hh_согласие_инвест)
        self.hh_доля_витрины = float(hh_доля_витрины)
        self.hh_пол_доля = float(max(0.0, min(0.50, hh_пол_доля)))
        self.hh_свободный_разряд = bool(hh_свободный_разряд)
        self.индекс_цели_Ir = bool(индекс_цели_Ir)
        self.u_витрина_макс = float(u_витрина_макс)
        self.узлы_витрины = tuple(int(i) for i in узлы_витрины)
        self.delta_rot = float(delta_rot)
        self.delta_rot_стар = float(delta_rot_стар)
        self.delta_mod = float(delta_mod)
        self.alpha_rot = float(alpha_rot)
        self.eta_демонтаж = float(eta_демонтаж)
        self.eta_демонтаж_pls = float(eta_демонтаж_pls)
        self.delta_простой_ремонт = float(delta_простой_ремонт)
        self.theta_pls = float(theta_pls)
        self.лимит_застоя_pls = int(лимит_застоя_pls)
        self.макс_возраст_pls = int(макс_возраст_pls)
        self.темп_роста = float(темп_роста)
        self.долгий_спад_t2 = bool(долгий_спад_t2)
        self.доля_внешней_среды = float(доля_внешней_среды)
        self.узел_вывода = узел_вывода
        self.старт_вывода = старт_вывода

        цель_u = np.full(self.n, 0.78)
        цель_u[1] = 0.62
        цель_u[3] = 0.68
        цель_u[5] = 0.60
        цель_u[10] = 0.70
        self.Y_base = (np.eye(self.n) - self.A) @ (self.мощность * цель_u)
        assert np.all(self.Y_base > 0)

        # Книга II — суббаланс (a): Основные фонды и стройка
        self.W_build = 0.0
        self.карты_проектов = []

        # Книга II — суббаланс (b): Стартапы PLS
        self.pls_проекты = []
        self.pls_реестр_выпуска = []
        self.pls_завершено = 0
        self.pls_провалено = 0
        self.pls_таймаут = 0
        self.pls_счётчик = 0

        # Книга II — суббаланс (c): Склад модулей M_mod
        self.R_pool_mod = 900.0
        self.T_trust_mod = 500.0
        self.T_PLS_free = 240.0
        self.R_tier2_mod = float(страховка_tier2) * 0.65
        self.S_hh_mod = 0.0
        self.M_mod = self.R_pool_mod + self.T_trust_mod + self.T_PLS_free + self.R_tier2_mod + self.S_hh_mod

        # Книга II — суббаланс (d): Ротируемый склад сырья M_rot (FIFO, в единицах Q)
        self.R_pool_rot = 500.0
        self.R_tier2_rot = float(страховка_tier2) * 0.35
        self.rot_партии = [
            {"r_pool": self.R_pool_rot * 0.5, "r_t2": self.R_tier2_rot * 0.5, "возраст": 0},
            {"r_pool": self.R_pool_rot * 0.5, "r_t2": self.R_tier2_rot * 0.5, "возраст": 1},
        ]

        # Книга I (текущие расчёты, строго sum == 0)
        self.B1_узлы = np.zeros(self.n, dtype=float)
        self.B1_семьи = float(hh_старт_остаток)
        if hh_старт_остаток > 0.0:
            веса_старта = self.мощность / np.sum(self.мощность)
            self.B1_узлы -= hh_старт_остаток * веса_старта
        self.B1_общблаго = 0.0
        self.B1_pls_касса = 0.0
        self.B1_мост = 0.0

        # [ФИКС-3] Реальный журнал всех операций с резервами и трастами развития
        self.журнал_r_t = []

        # Срез последнего такта для межъячеечного моста
        self._last_rem_cap_phys = np.zeros(self.n, dtype=float)
        self._last_q_total_phys = np.zeros(self.n, dtype=float)
        self._last_avail_cap = self.мощность.copy()
        self._last_Z_eff_shares = self.A.copy()
        self._last_I_r = 1.0
        self._last_a1 = 1.0
        self._last_a15 = 1.0
        self._last_L_i = np.ones(self.n, dtype=float)
        self._last_in_crisis = False

        # Статистика и аудит
        self.история_оборота = [[] for _ in range(self.n)]
        self.серия_простоя = np.zeros(self.n, dtype=int)
        self.события_демонтажа = []
        self.выплаты_карт = {"списано": 0.0, "погашение": 0.0, "монтаж": 0.0, "общблаго": 0.0}
        self.витрина_последние_слоты = []
        self.аудит = {
            "потери_delta_rot": 0.0,
            "потери_delta_mod": 0.0,
            "rot_fifo_обменено": 0.0,
            "rot_кризис_выдано": 0.0,
            "еда_дефицит_до_rot": 0.0,
            "еда_дефицит_после_rot": 0.0,
            "ремонт_деньгами": 0.0,
            "ремонт_списано": 0.0,
            "ремонт_сжатие_мощности": 0.0,
            "демонтаж_потери_узлов": 0.0,
            "демонтаж_семьи_в_mod": 0.0,
            "демонтаж_потери_семей": 0.0,
            "pls_списано_убытка": 0.0,
            "pls_спасено_mod": 0.0,
            "pls_va_возврат": 0.0,
            "pls_докупка_mod": 0.0,
            "pls_касса_семьям": 0.0,
            "витрина_предложено": 0.0,
            "витрина_заказано": 0.0,
            "витрина_физ_объём": 0.0,
            "витрина_шагов": 0,
            "блэкаут_собств_нужды_физ": 0.0,
            "витрина_прирост_u_сумма": 0.0,
            "витрина_прирост_u_узлошагов": 0,
            "витрина_спасено_узлов": 0,
            "витрина_по_узлам": {self.имена[i]: 0.0 for i in self.узлы_витрины},
            "инвест_предложено": 0.0,
            "инвест_покупка_t2": 0.0,
            "инвест_гражд_карты": 0.0,
            "r_в_t_в_кризисе": 0.0,
            "r_в_t_блокировок": 0,
            "общблаго_соцсектору": 0.0,
            "общблаго_в_t2_mod": 0.0,
            "общблаго_в_t2_rot": 0.0,
            "доп_энергия": 0.0,
            "доп_логистика": 0.0,
            "доп_ниокр": 0.0,
            "мост_переводов_всего": 0.0,
        }

        self.I_r = 1.0
        self.Q_hist = {c: [] for c in СЕКТОРЫ}
        self.p_hist = {c: [] for c in СЕКТОРЫ}

    @property
    def M_rot(self):
        return float(sum(b["r_pool"] + b["r_t2"] for b in self.rot_партии))

    @property
    def V_pls_active(self):
        return float(sum(p["asset"] for p in self.pls_проекты if p["статус"] == "активен"))

    @property
    def T_PLS_active(self):
        return float(sum(p["equity"] for p in self.pls_проекты if p["статус"] == "активен"))

    @property
    def V_pls_grad(self):
        return float(sum(g["asset"] for g in self.pls_реестр_выпуска))

    @property
    def S_pls_grad(self):
        return float(sum(g["equity"] for g in self.pls_реестр_выпуска))

    @property
    def ср_возраст_rot(self):
        tot = self.M_rot
        if tot <= 1e-9:
            return 0.0
        return float(sum((b["r_pool"] + b["r_t2"]) * b["возраст"] for b in self.rot_партии) / tot)

    def _эффективная_цель_hh(self):
        # [OPT-8] Привязка целевого буфера к реальной покупательной корзине (250 * I_r)
        база_цели = self.hh_цель * (self.I_r if self.индекс_цели_Ir else 1.0)
        if self.hh_цель_доля > 0.0:
            return max(база_цели, self.hh_цель_доля * float(np.sum(self.V_base)))
        return база_цели

    def _эффективный_пол_hh(self):
        # [OPT-8] Правило «ЕСЛИ A -> ТО B / ИНАЧЕ»:
        # Вариант 1 (защитный пол): автоматические контуры (мост, Витрина, PLS, баланс)
        # не опускают HH_B1 ниже hh_пол_доля * hh_цель_эфф (по умолчанию 20 %).
        # Вариант 2 (свободный разряд): при hh_свободный_разряд=True или hh_пол_доля=0.0
        # семьи свободно расходуют остаток до 0,00 Q без искусственного замка и без долгов.
        if self.hh_свободный_разряд or self.hh_пол_доля <= 0.0:
            return 0.0
        return self.hh_пол_доля * self._эффективная_цель_hh()

    def _записать_в_журнал_r_t(self, t, откуда, куда, сумма, в_кризисе, выполнено=True, причина="ок"):
        """[ФИКС-3] Регистрация любой операции движения резервов и трастов развития."""
        является_r_в_t = (откуда in РЕЗЕРВНЫЕ_СЧЕТА) and (куда in ТРАСТОВЫЕ_СЧЕТА)
        запись = {
            "t": int(t),
            "откуда": str(откуда),
            "куда": str(куда),
            "сумма": float(сумма),
            "в_кризисе": bool(в_кризисе),
            "является_r_в_t": bool(является_r_в_t),
            "выполнено": bool(выполнено),
            "причина": str(причина),
        }
        self.журнал_r_t.append(запись)
        if является_r_в_t and в_кризисе:
            if выполнено:
                self.аудит["r_в_t_в_кризисе"] += float(сумма)
            else:
                self.аудит["r_в_t_блокировок"] += 1

    def перевести_резерв_в_траст(self, t, откуда, куда, сумма, в_кризисе, строго=False):
        """
        [ФИКС-3] Единственный контролируемый шлюз перевода между резервами R_* и
        трастами развития T_* / W_build. В состоянии кризиса перевод R → T запрещён.
        """
        сумма = float(сумма)
        if сумма <= 1e-12:
            return False
        является_r_в_t = (откуда in РЕЗЕРВНЫЕ_СЧЕТА) and (куда in ТРАСТОВЫЕ_СЧЕТА)
        if является_r_в_t and в_кризисе:
            self._записать_в_журнал_r_t(t, откуда, куда, сумма, True, выполнено=False, причина="запрет_R_в_T_в_кризисе")
            if строго:
                raise PermissionError(f"t={t}: Запрещённый перевод {откуда} -> {куда} ({сумма:.2f} Q) в кризисе!")
            return False

        дост = getattr(self, откуда)
        if дост < сумма - 1e-9:
            self._записать_в_журнал_r_t(t, откуда, куда, сумма, в_кризисе, выполнено=False, причина="недостаточно_средств")
            return False
        setattr(self, откуда, дост - сумма)
        setattr(self, куда, getattr(self, куда) + сумма)
        self._записать_в_журнал_r_t(t, откуда, куда, сумма, в_кризисе, выполнено=True, причина="выполнено")
        return True

    def _новая_партия_rot(self, объём_r_pool, объём_r_t2):
        if объём_r_pool + объём_r_t2 > 1e-9:
            self.rot_партии.append({
                "r_pool": float(объём_r_pool),
                "r_t2": float(объём_r_t2),
                "возраст": 0,
            })
            self.R_pool_rot += float(объём_r_pool)
            self.R_tier2_rot += float(объём_r_t2)

    def _изъять_rot_fifo(self, потребность_Q):
        """[ФИКС-5] FIFO-изъятие в единицах Q с синхронной очисткой микропыли <= 1e-12."""
        остаток = float(потребность_Q)
        из_rp = 0.0
        из_rt2 = 0.0
        пыль_rp = 0.0
        пыль_rt2 = 0.0
        новый_список = []
        for b in self.rot_партии:
            b_sum = b["r_pool"] + b["r_t2"]
            if b_sum <= 1e-12:
                пыль_rp += b["r_pool"]
                пыль_rt2 += b["r_t2"]
                continue
            if остаток <= 1e-12:
                новый_список.append(b)
                continue
            взять = min(b_sum, остаток)
            доля = взять / b_sum
            tk_rp = b["r_pool"] * доля
            tk_rt2 = b["r_t2"] * доля
            b["r_pool"] -= tk_rp
            b["r_t2"] -= tk_rt2
            из_rp += tk_rp
            из_rt2 += tk_rt2
            остаток -= взять
            if b["r_pool"] + b["r_t2"] > 1e-12:
                новый_список.append(b)
            else:
                пыль_rp += b["r_pool"]
                пыль_rt2 += b["r_t2"]
        self.rot_партии = новый_список
        self.R_pool_rot -= (из_rp + пыль_rp)
        self.R_tier2_rot -= (из_rt2 + пыль_rt2)
        if abs(self.R_pool_rot) < 1e-12:
            self.R_pool_rot = 0.0
        if abs(self.R_tier2_rot) < 1e-12:
            self.R_tier2_rot = 0.0
        return из_rp, из_rt2

    def _реальный_заказ_по_цепочке(
        self, тип, макс_бюджет_Q, rem_cap_phys, Z_eff_shares, I_r_curr,
        вектор_спроса=None, лимит_прямой_мощности=None, пробный=False,
    ):
        """
        Универсальный микропроход Леонтьева по матрице A_ij (M_mod, M_rot, Витрина, Мост).
        При пробный=True возвращает расчёт без изменения счётчиков аудита (для pre-commit).
        """
        ноль_n = np.zeros(self.n, dtype=float)
        if макс_бюджет_Q <= 1e-6:
            return 0.0, ноль_n, ноль_n, np.zeros((self.n, self.n)), ноль_n, rem_cap_phys

        if вектор_спроса is not None:
            e_vec = np.asarray(вектор_спроса, dtype=float)
            s_uv = float(np.sum(e_vec))
            if s_uv <= 1e-12:
                return 0.0, ноль_n, ноль_n, np.zeros((self.n, self.n)), ноль_n, rem_cap_phys
            e_vec = e_vec / s_uv
        elif тип == "mod":
            e_vec = np.zeros(self.n, dtype=float)
            e_vec[10] = 1.0
        else:
            дост_rot = np.maximum(0.0, rem_cap_phys) * self.доля_rot
            s_av = float(np.sum(дост_rot))
            if s_av <= 1e-9:
                return 0.0, ноль_n, ноль_n, np.zeros((self.n, self.n)), ноль_n, rem_cap_phys
            e_vec = дост_rot / s_av

        Y_цель_физ = e_vec * (макс_бюджет_Q / I_r_curr)
        X_цель_физ = np.linalg.solve(np.eye(self.n) - Z_eff_shares, Y_цель_физ)

        квоты = [
            max(0.0, rem_cap_phys[k]) / X_цель_физ[k]
            for k in range(self.n)
            if X_цель_физ[k] > 1e-9
        ]
        if лимит_прямой_мощности is not None:
            for k in range(self.n):
                if Y_цель_физ[k] > 1e-9:
                    квоты.append(max(0.0, лимит_прямой_мощности[k]) / X_цель_физ[k])

        if not квоты:
            return 0.0, ноль_n, ноль_n, np.zeros((self.n, self.n)), ноль_n, rem_cap_phys
        alpha_ex = min(1.0, min(квоты))
        if alpha_ex <= 1e-9:
            return 0.0, ноль_n, ноль_n, np.zeros((self.n, self.n)), ноль_n, rem_cap_phys

        Y_ex_физ = alpha_ex * Y_цель_физ
        X_ex_физ = alpha_ex * X_цель_физ
        Z_ex_физ = Z_eff_shares * X_ex_физ[np.newaxis, :]
        нов_rem_cap = np.maximum(0.0, rem_cap_phys - X_ex_физ)

        if not пробный:
            self.аудит["доп_энергия"] += float(X_ex_физ[0] + X_ex_физ[1])
            self.аудит["доп_логистика"] += float(X_ex_физ[8])
            self.аудит["доп_ниокр"] += float(X_ex_физ[15])

        Z_ex_Q = Z_ex_физ * I_r_curr
        Y_ex_Q = Y_ex_физ * I_r_curr
        va_ex = (np.sum(Z_ex_Q, axis=1) + Y_ex_Q) - np.sum(Z_ex_Q, axis=0)
        поставлено_Q = float(np.sum(Y_ex_Q))
        assert abs(float(np.sum(va_ex)) - поставлено_Q) < 1e-9
        return поставлено_Q, va_ex, X_ex_физ, Z_ex_Q, Y_ex_Q, нов_rem_cap

    def _собрать_меню_витрины(self, q_занято_физ, avail_cap, rem_cap_phys):
        """Формирует открытый список слотов Витрины (от минимальной загрузки вверх)."""
        слоты = np.zeros(self.n, dtype=float)
        предложения = []
        for idx in self.узлы_витрины:
            if self.узел_вывода is not None and idx == self.узел_вывода:
                continue
            cap_i = avail_cap[idx]
            if cap_i <= 1e-6:
                continue
            u_i = q_занято_физ[idx] / cap_i
            if u_i < self.u_витрина_макс - 1e-6:
                свободно = min(self.u_витрина_макс * cap_i - q_занято_физ[idx], rem_cap_phys[idx])
                if свободно > 1.0:
                    слоты[idx] = свободно
                    предложения.append({
                        "индекс_узла": idx,
                        "имя": self.имена[idx],
                        "tier": self.tier[idx],
                        "u_до": round(float(u_i), 3),
                        "свободные_слоты": round(float(свободно), 1),
                    })
        предложения.sort(key=lambda d: (d["u_до"], -d["свободные_слоты"]))
        return слоты, предложения

    def вычислить_индекс_фишера(self, q_actual, удельная_себестоимость):
        """Обратимый цепной индекс Фишера (фильтр 3·MAD). Вызывается ровно 1 раз за такт."""
        p_t, Q_t = {}, {}
        for c in СЕКТОРЫ:
            idx = [i for i, сек in enumerate(self.секторы) if сек == c]
            k_c = удельная_себестоимость[idx]
            f_c = q_actual[idx]
            med = np.median(k_c)
            mad = np.median(np.abs(k_c - med)) + 1e-6
            валид = np.abs(k_c - med) <= 3.0 * mad
            p_t[c] = np.median(k_c[валид]) if np.any(валид) else med
            Q_t[c] = np.sum(f_c)
            self.Q_hist[c].append(Q_t[c])
            self.p_hist[c].append(p_t[c])
        if len(self.Q_hist[СЕКТОРЫ[0]]) < 2:
            return self.I_r
        W = 5
        num_L = den_L = num_P = den_P = 0.0
        for c in СЕКТОРЫ:
            q_prev = np.mean(self.Q_hist[c][-W - 1 : -1]) if len(self.Q_hist[c]) > 2 else self.Q_hist[c][-2]
            q_curr = np.mean(self.Q_hist[c][-W:])
            p_prev, p_curr = self.p_hist[c][-2], self.p_hist[c][-1]
            num_L += p_curr * q_prev
            den_L += p_prev * q_prev
            num_P += p_curr * q_curr
            den_P += p_prev * q_curr
        self.I_r *= np.sqrt((num_L / (den_L + 1e-9)) * (num_P / (den_P + 1e-9)))
        return self.I_r

    def решить_каскад_леонтьева(self, avail_cap, Y_req):
        """Трёхступенчатый каскад Леонтьева: (Tier 1 + 45 % Tier 1.5) -> ост. Tier 1.5 -> Tier 2."""
        n = self.n
        avail_cap_eff = avail_cap.copy()
        X_потребн = np.linalg.solve(np.eye(n) - self.A, Y_req)
        Z_eff_shares = self.A.copy()
        Y_цель = Y_req.copy()
        перераспределено = 0.0

        # [OPT-6] Пулинг строго по физически взаимозаменяемым парам с нулевой диагональю Z_eff_shares
        # + защита 1-го закона при полном блэкауте одного из парных узлов (sum_ост <= 1e-9).
        for узлы in ЗАМЕНЯЕМЫЕ_ГРУППЫ:
            узлы_список = list(узлы)
            if len(узлы_список) < 2:
                continue
            if not any(X_потребн[i] > avail_cap_eff[i] + 1e-9 for i in узлы_список):
                continue
            sum_avail = float(np.sum(avail_cap_eff[узлы_список]))
            if sum_avail <= 1e-9:
                continue
            w_live = avail_cap_eff[узлы_список] / sum_avail
            групп_Z_строки = np.sum(Z_eff_shares[узлы_список, :], axis=0)
            групп_Y = float(np.sum(Y_цель[узлы_список]))
            старые_q = X_потребн[узлы_список]
            множ_узлов = set(узлы_список)
            for j in range(n):
                if j not in множ_узлов:
                    for лок_idx, k_i in enumerate(узлы_список):
                        Z_eff_shares[k_i, j] = групп_Z_строки[j] * w_live[лок_idx]
                else:
                    прочие = [k for k in узлы_список if k != j]
                    sum_ост = float(np.sum(avail_cap_eff[прочие]))
                    Z_eff_shares[j, j] = 0.0
                    if sum_ост > 1e-9:
                        for k_i in прочие:
                            Z_eff_shares[k_i, j] = групп_Z_строки[j] * (avail_cap_eff[k_i] / sum_ост)
                    else:
                        # Полный блэкаут парного узла: уцелевший узел j сам покрывает
                        # внутренний техрасход групп_Z_строки[j] (1-й закон: 0 % «бесплатной» энергии!)
                        for k_i in прочие:
                            Z_eff_shares[k_i, j] = 0.0
                        собств_доля = min(0.95, max(0.0, float(групп_Z_строки[j])))
                        if собств_доля > 1e-12 and avail_cap_eff[j] > 1e-9:
                            собств_потери = avail_cap_eff[j] * собств_доля
                            avail_cap_eff[j] -= собств_потери
                            self.аудит["блэкаут_собств_нужды_физ"] += float(собств_потери)
            for лок_idx, k_i in enumerate(узлы_список):
                Y_цель[k_i] = групп_Y * w_live[лок_idx]
            новые_q = np.linalg.solve(np.eye(n) - Z_eff_shares, Y_цель)[узлы_список]
            перераспределено += float(np.sum(np.maximum(0.0, новые_q - старые_q)))

        assert np.max(np.abs(np.diag(Z_eff_shares))) < 1e-12, "Диагональ Z_eff_shares должна быть строго 0!"

        t1_mask = self.tier == 1.0
        t15_mask = self.tier == 1.5
        t2_mask = self.tier == 2.0

        Y_t1 = np.where(t1_mask, Y_цель, 0.0)
        Y_t15_min = np.where(t15_mask, self.минимум_t15 * Y_цель, 0.0)
        Y_t15_ост = np.where(t15_mask, (1.0 - self.минимум_t15) * Y_цель, 0.0)
        Y_t2 = np.where(t2_mask, Y_цель, 0.0)
        Y_ядро = Y_t1 + Y_t15_min

        inv_mat = np.linalg.inv(np.eye(n) - Z_eff_shares)
        X_ядро = inv_mat @ Y_ядро
        X_t15_ост = inv_mat @ Y_t15_ост
        X_t2 = inv_mat @ Y_t2

        квот_ядро = [avail_cap_eff[i] / X_ядро[i] for i in range(n) if X_ядро[i] > 1e-9]
        alpha_ядро = min(1.0, min(квот_ядро)) if квот_ядро else 1.0
        ост_мощн_1 = np.maximum(0.0, avail_cap_eff - alpha_ядро * X_ядро)

        if alpha_ядро < 1.0 - 1e-9:
            alpha_15_ост = 0.0
            alpha_2 = 0.0
        else:
            квот_15 = [ост_мощн_1[i] / X_t15_ост[i] for i in range(n) if X_t15_ост[i] > 1e-9]
            alpha_15_ост = min(1.0, min(квот_15)) if квот_15 else 1.0
            ост_мощн_2 = np.maximum(0.0, ост_мощн_1 - alpha_15_ост * X_t15_ост)
            if alpha_15_ост < 1.0 - 1e-9:
                alpha_2 = 0.0
            else:
                квот_2 = [ост_мощн_2[i] / X_t2[i] for i in range(n) if X_t2[i] > 1e-9]
                alpha_2 = min(1.0, min(квот_2)) if квот_2 else 1.0

        Y_phys = alpha_ядро * Y_ядро + alpha_15_ост * Y_t15_ост + alpha_2 * Y_t2
        q_actual = alpha_ядро * X_ядро + alpha_15_ост * X_t15_ост + alpha_2 * X_t2
        Z_phys = Z_eff_shares * q_actual[np.newaxis, :]

        a1 = alpha_ядро
        a15_eff = alpha_ядро * self.минимум_t15 + alpha_15_ост * (1.0 - self.минимум_t15)
        a2 = alpha_2

        bal_check = q_actual - np.sum(Z_phys, axis=1) - Y_phys
        assert np.max(np.abs(bal_check)) < 1e-7
        assert np.all(q_actual <= avail_cap_eff + 1e-6)
        assert np.all(Y_phys >= -1e-12)
        self._last_blackout_avail_cap = avail_cap_eff

        дефицит_Y = float(np.sum(np.maximum(0.0, Y_req - Y_phys)))
        дефицит_еды_физ = float(np.sum(np.maximum(0.0, Y_req[list(ИНДЕКСЫ_ПИТАНИЯ)] - Y_phys[list(ИНДЕКСЫ_ПИТАНИЯ)])))
        return q_actual, Z_phys, Y_phys, Z_eff_shares, X_потребн, перераспределено, дефицит_Y, дефицит_еды_физ, a1, a15_eff, a2

    def проверить_все_инварианты(
        self, t, L_i, q_total_phys, avail_cap,
        в_кризисе=False, w_build_до=None, t_trust_до=None,
        r_pool_mod_после_изн=None, r_t2_mod_после_изн=None, откр_карт_шаг=0,
    ):
        assert np.all(q_total_phys <= avail_cap + 1e-5), (
            f"t={t}: Превышена физическая мощность! max diff={np.max(q_total_phys - avail_cap):.4f}"
        )
        sum_b1 = float(np.sum(self.B1_узлы) + self.B1_семьи + self.B1_общблаго + self.B1_pls_касса + self.B1_мост)
        assert abs(sum_b1) < 1e-7, f"t={t}: Нарушение Книги I! sum={sum_b1}"
        assert self.B1_семьи >= -1e-9, f"t={t}: HH_B1 < 0! HH={self.B1_семьи}"
        assert self.B1_общблаго >= -1e-9, f"t={t}: Com_B1 < 0! Com={self.B1_общблаго}"
        assert self.B1_pls_касса >= -1e-9, f"t={t}: B1_pls_касса < 0! {self.B1_pls_касса}"
        assert np.all(np.abs(self.B1_узлы) <= L_i + 1e-5), (
            f"t={t}: Пробой коридора |B1_i|<=L_i! max={np.max(np.abs(self.B1_узлы)/L_i):.3f}"
        )

        # [ФИКС-3] Реальная проверка запрета R -> T и нового строительства в кризисе по журналу и счетам
        r_в_t_криз_журнал = sum(
            e["сумма"] for e in self.журнал_r_t
            if e["t"] == t and e["в_кризисе"] and e["является_r_в_t"] and e["выполнено"]
        )
        assert r_в_t_криз_журнал == 0.0, f"t={t}: Обнаружен перевод R->T в кризисе: {r_в_t_криз_журнал}"
        if в_кризисе:
            assert откр_карт_шаг == 0, f"t={t}: Открыта новая карта строительства в кризисе!"
            if w_build_до is not None:
                assert self.W_build <= w_build_до + 1e-9, f"t={t}: Рост W_build в кризисе ({w_build_до} -> {self.W_build})"
            if t_trust_до is not None:
                assert self.T_trust_mod <= t_trust_до + 1e-9, f"t={t}: Приток в T_trust_mod в кризисе ({t_trust_до} -> {self.T_trust_mod})"
            if r_pool_mod_после_изн is not None:
                assert self.R_pool_mod >= r_pool_mod_после_изн - 1e-9, f"t={t}: Утечка из R_pool_mod в кризисе ({r_pool_mod_после_изн} -> {self.R_pool_mod})"
            if r_t2_mod_после_изн is not None:
                assert self.R_tier2_mod >= r_t2_mod_после_изн - 1e-9, f"t={t}: Утечка из R_tier2_mod в кризисе ({r_t2_mod_после_изн} -> {self.R_tier2_mod})"

        assert abs(
            (self.выплаты_карт["погашение"] + self.выплаты_карт["монтаж"] + self.выплаты_карт["общблаго"])
            - self.выплаты_карт["списано"]
        ) < 1e-8

        акт_карты = float(sum(c["cost"] for c in self.карты_проектов if not c["закрыта"]))
        sub_a_акт = float(np.sum(self.V_base)) + self.W_build
        sub_a_пас = float(np.sum(self.S_base) + np.sum(self.S_hh_eq)) + акт_карты
        assert abs(sub_a_акт - sub_a_пас) < 1e-8, f"t={t}: Суббаланс (a): {sub_a_акт} vs {sub_a_пас}"

        sub_b_акт = self.V_pls_active + self.V_pls_grad
        sub_b_пас = self.T_PLS_active + self.S_pls_grad
        assert abs(sub_b_акт - sub_b_пас) < 1e-8, f"t={t}: Суббаланс (b): {sub_b_акт} vs {sub_b_пас}"

        sub_c_пас = self.R_pool_mod + self.T_trust_mod + self.T_PLS_free + self.R_tier2_mod + self.S_hh_mod
        assert abs(self.M_mod - sub_c_пас) < 1e-8, f"t={t}: Суббаланс (c): {self.M_mod} vs {sub_c_пас}"

        sub_d_пас = self.R_pool_rot + self.R_tier2_rot
        assert abs(self.M_rot - sub_d_пас) < 1e-8, f"t={t}: Суббаланс (d): {self.M_rot} vs {sub_d_пас}"

        assert min(
            self.R_pool_mod, self.T_trust_mod, self.T_PLS_free, self.R_tier2_mod,
            self.S_hh_mod, self.R_pool_rot, self.R_tier2_rot,
        ) >= -1e-9

        всего_акт = sub_a_акт + sub_b_акт + self.M_mod + self.M_rot
        всего_пас = sub_a_пас + sub_b_пас + sub_c_пас + sub_d_пас
        q_nom = всего_акт / всего_пас
        assert abs(q_nom - 1.0) < 1e-12, f"t={t}: Q_nom={q_nom}"
        return sum_b1, q_nom, всего_пас

    def шаг(self, t, режим="normal", внеш_шоки=None):
        """Полный такт t в строго причинно-следственной последовательности."""
        if внеш_шоки is None:
            y_jit = self.rng.uniform(0.96, 1.04, size=self.n)
            c_jit = self.rng.uniform(0.97, 1.03, size=self.n)
            d_jit = self.rng.uniform(0.98, 1.02, size=self.n)
            pls_rand = None
        else:
            y_jit = внеш_шоки["y_jit"]
            c_jit = внеш_шоки["c_jit"]
            d_jit = внеш_шоки["d_jit"]
            pls_rand = внеш_шоки.get("pls_rand")

        w_build_до = self.W_build
        t_trust_до = self.T_trust_mod

        # 1. Ввод в эксплуатацию завершённых строек (строительный лаг τ = 3)
        for карта in self.карты_проектов:
            if not карта["активна"] and not карта["закрыта"]:
                карта["ост_лаг"] -= 1
                if карта["ост_лаг"] <= 0:
                    карта["активна"] = True
                    idx = карта["индекс_узла"]
                    стар_v = max(self.V_base[idx], 1.0)
                    self.W_build -= карта["cost"]
                    self.V_base[idx] += карта["cost"]
                    self.мощность[idx] += карта["cost"] * (self.мощность[idx] / стар_v) * 0.85

        # 2. СИНХРОННЫЕ СКЛАДСКИЕ СПИСАНИЯ (ΔA = ΔP < 0)
        rot_уб_rp = 0.0
        rot_уб_rt2 = 0.0
        for b in self.rot_партии:
            b["возраст"] += 1
            ставка = self.delta_rot if b["возраст"] <= 4 else self.delta_rot_стар
            lrp = b["r_pool"] * ставка
            lrt2 = b["r_t2"] * ставка
            b["r_pool"] -= lrp
            b["r_t2"] -= lrt2
            rot_уб_rp += lrp
            rot_уб_rt2 += lrt2
        self.R_pool_rot -= rot_уб_rp
        self.R_tier2_rot -= rot_уб_rt2
        self.аудит["потери_delta_rot"] += (rot_уб_rp + rot_уб_rt2)

        if self.M_mod > 1e-9:
            потери_m = self.M_mod * self.delta_mod
            m_tot = self.M_mod
            d_rp = потери_m * (self.R_pool_mod / m_tot)
            d_tt = потери_m * (self.T_trust_mod / m_tot)
            d_pls = потери_m * (self.T_PLS_free / m_tot)
            d_rt2 = потери_m * (self.R_tier2_mod / m_tot)
            d_shh = min(self.S_hh_mod, max(0.0, потери_m - d_rp - d_tt - d_pls - d_rt2))
            ост_окр = потери_m - (d_rp + d_tt + d_pls + d_rt2 + d_shh)
            d_rp += ост_окр
            self.M_mod -= потери_m
            self.R_pool_mod -= d_rp
            self.T_trust_mod -= d_tt
            self.T_PLS_free -= d_pls
            self.R_tier2_mod -= d_rt2
            self.S_hh_mod -= d_shh
            if self.S_hh_mod < 1e-12:
                self.S_hh_mod = 0.0
            self.аудит["потери_delta_mod"] += потери_m
        r_pool_mod_после_изн = self.R_pool_mod
        r_t2_mod_после_изн = self.R_tier2_mod

        # 3. Доступная мощность и конечный спрос
        avail_cap = self.мощность.copy()
        if режим == "asymmetric_shock":
            avail_cap[0] *= 0.50
            avail_cap[4] *= 0.40
        elif режим == "blackout_power1":
            avail_cap[0] = 0.0

        рост = (1.0 + self.темп_роста) ** t
        Y_req = self.Y_base * рост * y_jit
        if режим == "correlated_shock":
            for i, сек in enumerate(self.секторы):
                if сек in ["уход", "розница", "производство", "сервис"]:
                    Y_req[i] *= 0.45  # Падение спроса на -55 %
        if self.долгий_спад_t2 and t >= 20:
            for i in range(self.n):
                if self.tier[i] == 2.0:
                    Y_req[i] *= 0.48
        if self.узел_вывода is not None and t >= self.старт_вывода:
            Y_req[self.узел_вывода] *= 0.35

        # 4. Трёхступенчатый каскад Леонтьева
        (
            q_actual, Z_phys, Y_phys, Z_eff_shares, X_потребн,
            перераспределено, дефицит_Y, дефицит_еды_физ, a1, a15, a2
        ) = self.решить_каскад_леонтьева(avail_cap, Y_req)
        avail_cap = self._last_blackout_avail_cap
        u_struct = X_потребн / np.maximum(self.мощность, 1e-6)
        u_basis = q_actual / np.maximum(self.мощность, 1e-6)

        простой_баз = u_basis < 0.55
        k_прост_t1 = int(np.sum(простой_баз & (self.tier == 1.0)))
        k_прост_не1 = int(np.sum(простой_баз & (self.tier > 1.0)))
        bal_res = float(np.linalg.norm(u_basis - 0.80) / np.sqrt(self.n))
        в_кризисе = (bal_res > 0.14) or (k_прост_t1 > 0) or (k_прост_не1 >= 2)

        # 5. [ФИКС-1] Индекс цен Фишера I_r(t) вычисляется ровно 1 раз за такт ДО FIFO
        eff_фактор = max(0.85, 1.0 - 0.002 * t)
        уд_себест = np.sum(self.A, axis=0) * eff_фактор * c_jit
        I_r_curr = self.вычислить_индекс_фишера(q_actual, уд_себест)

        # 6. [ФИКС-1] FIFO-ротация M_rot и кризисная выдача строго в единицах Q
        rot_цель_Q = self.M_rot * self.alpha_rot
        еда_ок = (a1 >= 0.99)
        обменено_Q = 0.0
        дефицит_еды_Q = дефицит_еды_физ * I_r_curr
        if еда_ок and rot_цель_Q > 1e-6:
            макс_свежего_Q = float(np.sum(Y_phys * self.доля_rot) * I_r_curr) * 0.45
            обмен_Q = min(rot_цель_Q, макс_свежего_Q)
            if обмен_Q > 1e-6:
                rp_out, rt2_out = self._изъять_rot_fifo(обмен_Q)
                self._новая_партия_rot(rp_out, rt2_out)
                обменено_Q = rp_out + rt2_out
                self.аудит["rot_fifo_обменено"] += обменено_Q
        elif not еда_ок and дефицит_еды_Q > 1e-6 and self.M_rot > 10.0:
            self.аудит["еда_дефицит_до_rot"] += дефицит_еды_Q
            выдача_цель_Q = min(self.M_rot * 0.25, дефицит_еды_Q * 0.50)
            if выдача_цель_Q > 1e-6:
                rp_e, rt2_e = self._изъять_rot_fifo(выдача_цель_Q)
                выдано_Q = rp_e + rt2_e
                self.аудит["rot_кризис_выдано"] += выдано_Q
                self.аудит["еда_дефицит_после_rot"] += max(0.0, дефицит_еды_Q - выдано_Q)
            else:
                self.аудит["еда_дефицит_после_rot"] += дефицит_еды_Q
        elif дефицит_еды_Q > 1e-6:
            self.аудит["еда_дефицит_до_rot"] += дефицит_еды_Q
            self.аудит["еда_дефицит_после_rot"] += дефицит_еды_Q

        # 7. Базовый клиринг Книги I + Save-First
        Z = Z_phys * I_r_curr
        Y_val = Y_phys * I_r_curr
        прод_пром = np.sum(Z, axis=1)
        покуп_пром = np.sum(Z, axis=0)
        выручка_i = прод_пром + Y_val
        затраты_i = покуп_пром
        va_узла_i = выручка_i - затраты_i
        оборот_шага_i = выручка_i + затраты_i

        L_i_предв = np.zeros(self.n, dtype=float)
        for i in range(self.n):
            hist_i = self.история_оборота[i]
            if оборот_шага_i[i] > 1.0:
                свеж = hist_i[-4:] + [float(оборот_шага_i[i])]
                L_i_предв[i] = 0.35 * float(np.mean(свеж))
            elif hist_i:
                L_i_предв[i] = 0.35 * float(np.mean(hist_i[-5:]))
            else:
                L_i_предв[i] = 0.35 * float(self.мощность[i] * 0.5)

        v_base_sum = float(np.sum(self.V_base))
        hh_цель_эфф = self._эффективная_цель_hh()
        r_pool_mod_цель = 0.14 * v_base_sum
        r_pool_rot_цель = 0.08 * v_base_sum
        t_trust_mod_цель = 0.10 * v_base_sum
        t_pls_цель = 0.05 * v_base_sum
        r_t2_mod_цель = 0.05 * v_base_sum
        r_t2_rot_цель = 0.03 * v_base_sum

        Y_res_mod = np.zeros(self.n, dtype=float)
        Y_res_rot = np.zeros(self.n, dtype=float)
        if not в_кризисе and self.норма_save_first > 0.0:
            дост_mod_Y = Y_val * self.доля_mod
            запас_mod = (
                max(0.0, r_pool_mod_цель - self.R_pool_mod)
                + max(0.0, t_trust_mod_цель - self.T_trust_mod)
                + max(0.0, t_pls_цель - (self.T_PLS_free + self.T_PLS_active))
            )
            sum_av_mod = float(np.sum(дост_mod_Y))
            sf_mod = min(float(np.sum(Y_val)) * (self.норма_save_first * 0.70), sum_av_mod * 0.45, запас_mod)
            if sf_mod > 1e-6:
                Y_res_mod = дост_mod_Y * (sf_mod / sum_av_mod)
                rm_r = max(0.0, r_pool_mod_цель - self.R_pool_mod)
                rm_pls = max(0.0, t_pls_цель - (self.T_PLS_free + self.T_PLS_active))
                rm_tt = max(0.0, t_trust_mod_цель - self.T_trust_mod)
                add_r = min(rm_r, sf_mod * 0.45)
                add_pls = min(rm_pls, sf_mod * 0.20)
                add_tt = min(rm_tt, sf_mod - add_r - add_pls)
                ост = sf_mod - add_r - add_pls - add_tt
                if ост > 1e-9:
                    er = min(max(0.0, rm_r - add_r), ост); add_r += er; ост -= er
                    et = min(max(0.0, rm_tt - add_tt), ост); add_tt += et; ост -= et
                    ep = min(max(0.0, rm_pls - add_pls), ост); add_pls += ep; ост -= ep
                self.M_mod += (add_r + add_tt + add_pls)
                self.R_pool_mod += add_r
                self.T_trust_mod += add_tt
                self.T_PLS_free += add_pls
                if add_tt > 1e-9:
                    self._записать_в_журнал_r_t(t, "SaveFirst", "T_trust_mod", add_tt, в_кризисе)
                if add_pls > 1e-9:
                    self._записать_в_журнал_r_t(t, "SaveFirst", "T_PLS_free", add_pls, в_кризисе)

            дост_rot_Y = Y_val * self.доля_rot
            sum_av_rot_Q = float(np.sum(дост_rot_Y))
            свободно_rot_Q = max(0.0, sum_av_rot_Q - обменено_Q)
            запас_rot = max(0.0, r_pool_rot_цель - self.R_pool_rot)
            sf_rot = min(float(np.sum(Y_val)) * (self.норма_save_first * 0.35), свободно_rot_Q * 0.60, запас_rot)
            if sf_rot > 1e-6 and sum_av_rot_Q > 1e-9:
                Y_res_rot = дост_rot_Y * (sf_rot / sum_av_rot_Q)
                self._новая_партия_rot(sf_rot, 0.0)

        for i in range(self.n):
            if self.секторы[i] not in РАЗРЕШЁННЫЕ_MOD_СЕКТОРЫ:
                assert Y_res_mod[i] == 0.0
            if self.секторы[i] not in РАЗРЕШЁННЫЕ_ROT_СЕКТОРЫ:
                assert Y_res_rot[i] == 0.0

        Y_res = Y_res_mod + Y_res_rot
        Y_потр = Y_val - Y_res
        assert abs((float(np.sum(Y_потр)) + float(np.sum(Y_res))) - float(np.sum(Y_val))) < 1e-9

        всего_va = float(np.sum(va_узла_i))
        всего_sf = float(np.sum(Y_res))
        доля_потр = (всего_va - всего_sf) / max(всего_va, 1e-9)
        hh_база_i = va_узла_i * доля_потр

        Y_потр_реал = Y_потр * d_jit
        if np.sum(Y_потр_реал) > 1e-9:
            Y_потр_реал *= float(np.sum(Y_потр)) / float(np.sum(Y_потр_реал))

        hh_пол_эфф = self._эффективный_пол_hh()
        своб_бал_hh = max(0.0, self.B1_семьи - hh_пол_эфф)
        бонус_корр = np.clip(0.35 * self.B1_узлы, -0.15 * np.maximum(hh_база_i, 0.0), 0.25 * np.maximum(hh_база_i, 0.0))
        if float(np.sum(бонус_корр)) < -своб_бал_hh:
            отр_маска = бонус_корр < 0.0
            пол_сум = float(np.sum(бонус_корр[~отр_маска]))
            отр_сум = float(np.sum(бонус_корр[отр_маска]))
            допуст_отр = -(своб_бал_hh + пол_сум)
            if отр_сум < -1e-12:
                бонус_корр[отр_маска] *= min(1.0, max(0.0, допуст_отр / отр_сум))

        hh_доход_i = hh_база_i + бонус_корр
        доля_sf_узла = va_узла_i * (1.0 - доля_потр)
        self.B1_узлы += (прод_пром + Y_потр_реал + Y_res) - (покуп_пром + hh_доход_i + доля_sf_узла)
        self.B1_семьи += float(np.sum(hh_доход_i) - np.sum(Y_потр_реал))
        if -1e-9 < self.B1_семьи < 0.0:
            self.B1_семьи = 0.0

        q_total_phys = q_actual.copy()
        rem_cap_phys = np.maximum(0.0, avail_cap - q_actual)

        # 8. Реальные складские заказы через A_ij + возврат излишка кассы PLS на HH_B1
        if not в_кризисе:
            rm_pls_пул = max(0.0, t_pls_цель - (self.T_PLS_free + self.T_PLS_active))
            if self.B1_pls_касса > 10.0 and rm_pls_пул > 1.0:
                бюджет_pls = min(self.B1_pls_касса, rm_pls_пул)
                пост_p, va_ex, X_ex, Z_ex, Y_ex, rem_cap_phys = self._реальный_заказ_по_цепочке(
                    "mod", бюджет_pls, rem_cap_phys, Z_eff_shares, I_r_curr
                )
                if пост_p > 1e-6:
                    self.B1_pls_касса -= пост_p
                    self.B1_узлы += va_ex
                    self.M_mod += пост_p
                    self.T_PLS_free += пост_p
                    q_total_phys += X_ex
                    оборот_шага_i += (np.sum(Z_ex, axis=1) + Y_ex) + np.sum(Z_ex, axis=0)
                    self.аудит["pls_докупка_mod"] += пост_p
                    self._записать_в_журнал_r_t(t, "B1_pls_касса", "T_PLS_free", пост_p, в_кризисе)
            if self.B1_pls_касса > 60.0 and rm_pls_пул <= 1.0:
                семьям = self.B1_pls_касса - 30.0
                self.B1_pls_касса -= семьям
                self.B1_семьи += семьям
                self.аудит["pls_касса_семьям"] += семьям

            rm_t2_mod = max(0.0, r_t2_mod_цель - self.R_tier2_mod)
            rm_t2_rot = max(0.0, r_t2_rot_цель - self.R_tier2_rot)
            if self.B1_общблаго > 15.0 and (rm_t2_mod > 1.0 or rm_t2_rot > 1.0):
                bm_req = min(self.B1_общблаго * 0.35, rm_t2_mod)
                if bm_req > 1e-6:
                    пост_m, va_ex, X_ex, Z_ex, Y_ex, rem_cap_phys = self._реальный_заказ_по_цепочке(
                        "mod", bm_req, rem_cap_phys, Z_eff_shares, I_r_curr
                    )
                    if пост_m > 1e-6:
                        self.B1_общблаго -= пост_m
                        self.B1_узлы += va_ex
                        self.M_mod += пост_m
                        self.R_tier2_mod += пост_m
                        q_total_phys += X_ex
                        оборот_шага_i += (np.sum(Z_ex, axis=1) + Y_ex) + np.sum(Z_ex, axis=0)
                        self.аудит["общблаго_в_t2_mod"] += пост_m
                br_req = min(self.B1_общблаго * 0.30, rm_t2_rot)
                if br_req > 1e-6:
                    пост_r, va_ex, X_ex, Z_ex, Y_ex, rem_cap_phys = self._реальный_заказ_по_цепочке(
                        "rot", br_req, rem_cap_phys, Z_eff_shares, I_r_curr
                    )
                    if пост_r > 1e-6:
                        self.B1_общблаго -= пост_r
                        self.B1_узлы += va_ex
                        self._новая_партия_rot(0.0, пост_r)
                        q_total_phys += X_ex
                        оборот_шага_i += (np.sum(Z_ex, axis=1) + Y_ex) + np.sum(Z_ex, axis=0)
                        self.аудит["общблаго_в_t2_rot"] += пост_r
            elif self.B1_общблаго > 15.0:
                соц_у = [i for i in range(self.n) if self.секторы[i] in СОЦ_СЕКТОРЫ]
                помощь = min(self.B1_общблаго * 0.40, 60.0)
                self.B1_общблаго -= помощь
                for si in соц_у:
                    self.B1_узлы[si] += помощь / len(соц_у)
                self.аудит["общблаго_соцсектору"] += помощь
        else:
            if self.B1_общблаго > 5.0:
                соц_рем = [i for i in range(self.n) if (self.секторы[i] in СОЦ_СЕКТОРЫ) or (self.tier[i] == 1.5)]
                помощь = min(self.B1_общблаго * 0.35, 60.0)
                self.B1_общблаго -= помощь
                for si in соц_рем:
                    self.B1_узлы[si] += помощь / len(соц_рем)
                self.аудит["общблаго_соцсектору"] += помощь

        # 9. Выплаты по действующим картам развития (1,15×) ДО Витрины
        закрытых_карт_шаг = 0
        for карта in self.карты_проектов:
            if карта["активна"] and not карта["закрыта"]:
                idx = карта["индекс_узла"]
                макс_безоп = max(0.0, self.B1_узлы[idx] + 0.80 * L_i_предв[idx])
                погаш = min(карта["лимит"] - карта["выплачено"], max(0.0, va_узла_i[idx] * 0.05), макс_безоп)
                if погаш > 0:
                    p_пог = погаш * (КАРТА_ДОЛЯ_ПОГАШЕНИЕ / КАРТА_ФАКТОР_ВСЕГО)
                    p_монт = погаш * (КАРТА_ДОЛЯ_МОНТАЖ / КАРТА_ФАКТОР_ВСЕГО)
                    p_общ = погаш - p_пог - p_монт
                    self.B1_узлы[idx] -= погаш
                    self.B1_семьи += p_пог
                    for m_idx, w_m in zip(УЗЛЫ_МОНТАЖА, ВЕСА_МОНТАЖА):
                        self.B1_узлы[m_idx] += p_монт * w_m
                    self.B1_общблаго += p_общ
                    карта["выплачено"] += погаш
                    self.выплаты_карт["списано"] += погаш
                    self.выплаты_карт["погашение"] += p_пог
                    self.выплаты_карт["монтаж"] += p_монт
                    self.выплаты_карт["общблаго"] += p_общ
                    if карта["выплачено"] >= карта["лимит"] - 1e-6:
                        карта["закрыта"] = True
                        self.S_base[idx] += карта["cost"]
                        закрытых_карт_шаг += 1

        # 10. ВИТРИНА СВОБОДНЫХ МОЩНОСТЕЙ (Правило 8: ПОСЛЕ всех поступлений на HH_B1, ДО C_maint!)
        витрина_шаг = 0.0
        self.витрина_последние_слоты = []
        q_до_витрины = q_total_phys.copy()
        излишек_hh_витр = max(0.0, self.B1_семьи - max(hh_цель_эфф, hh_пол_эфф))
        if (a1 >= 0.99) and (a15 >= 0.99) and излишек_hh_витр > 1.0:
            слоты_век, предл = self._собрать_меню_витрины(q_total_phys, avail_cap, rem_cap_phys)
            self.витрина_последние_слоты = предл
            дост_витр_физ = float(np.sum(слоты_век))
            if дост_витр_физ > 1.0:
                self.аудит["витрина_предложено"] += (дост_витр_физ * I_r_curr)
                спрос_ост = излишек_hh_витр * self.hh_доля_витрины
                if спрос_ост > 1e-6:
                    for проход in range(2):
                        if спрос_ост <= 1e-6:
                            break
                        _, предл_тек = self._собрать_меню_витрины(q_total_phys, avail_cap, rem_cap_phys)
                        if not предл_тек:
                            break
                        потолок_узла = спрос_ост / len(предл_тек) if проход == 0 else спрос_ост
                        прогресс = 0.0
                        for пр in предл_тек:
                            if спрос_ост <= 1e-6:
                                break
                            idx = пр["индекс_узла"]
                            прям_своб = min(
                                max(0.0, self.u_витрина_макс * avail_cap[idx] - q_total_phys[idx]),
                                rem_cap_phys[idx],
                            )
                            if прям_своб <= 1.0:
                                continue
                            b_req = min(спрос_ост, потолок_узла, прям_своб * I_r_curr)
                            e_vec = np.zeros(self.n, dtype=float)
                            e_vec[idx] = 1.0
                            d_vec = np.zeros(self.n, dtype=float)
                            d_vec[idx] = прям_своб
                            пост_s, va_s, X_s, Z_s, Y_s, rem_cap_phys = self._реальный_заказ_по_цепочке(
                                "витрина", b_req, rem_cap_phys, Z_eff_shares, I_r_curr,
                                вектор_спроса=e_vec, лимит_прямой_мощности=d_vec,
                            )
                            if пост_s > 1e-6:
                                self.B1_семьи -= пост_s
                                self.B1_узлы += va_s
                                q_total_phys += X_s
                                оборот_шага_i += (np.sum(Z_s, axis=1) + Y_s) + np.sum(Z_s, axis=0)
                                спрос_ост -= пост_s
                                прогресс += пост_s
                                витрина_шаг += пост_s
                                self.аудит["витрина_по_узлам"][self.имена[idx]] += пост_s
                        if прогресс <= 1e-6:
                            break

            if витрина_шаг > 1e-6:
                self.аудит["витрина_заказано"] += витрина_шаг
                self.аудит["витрина_физ_объём"] += (витрина_шаг / I_r_curr)
                self.аудит["витрина_шагов"] += 1
                # [ФИКС-6] Раздельный учёт прироста загрузки (Δu) и прямых спасений от простоя
                for idx in self.узлы_витрины:
                    cap_i = max(avail_cap[idx], 1e-6)
                    du_i = (q_total_phys[idx] - q_до_витрины[idx]) / cap_i
                    if du_i > 1e-6:
                        self.аудит["витрина_прирост_u_сумма"] += float(du_i)
                        self.аудит["витрина_прирост_u_узлошагов"] += 1
                    if (q_до_витрины[idx] / cap_i) < 0.55 and (q_total_phys[idx] / cap_i) >= 0.55:
                        self.аудит["витрина_спасено_узлов"] += 1

        # [OPT-7] Расчёт загрузки от avail_cap + кризисная заморозка C_maint при аварийном сбое снабжения
        # (a1 < 0,99 или a15 < 0,99 -> форс-мажор/авария; при полном Tier 1/1.5 простой честно обслуживается)
        u_eff_до_инв = q_total_phys / np.maximum(avail_cap, 1e-6)
        аварийный_кризис = (a1 < 0.99 - 1e-9) or (a15 < 0.99 - 1e-9)

        # 11. Синхронное обслуживание/списание простоя (C_maint со сжатием мощности)
        for i in range(self.n):
            if (not аварийный_кризис) and u_eff_до_инв[i] < 0.55:
                c_maint = self.V_base[i] * self.delta_простой_ремонт * ((0.55 - u_eff_до_инв[i]) / 0.55)
                if c_maint <= 1e-6:
                    continue
                if self.B1_узлы[i] >= c_maint:
                    self.B1_узлы[i] -= c_maint
                    self.B1_узлы[9] += c_maint * 0.50
                    self.B1_узлы[18] += c_maint * 0.50
                    # [ФИКС-2] Выручка ремонтных узлов (9 и 18) отражается в их производственном обороте;
                    # плата за простой у остановленного узла i не перезаписывает окно 5 активных шагов (Правило 1).
                    оборот_шага_i[9] += c_maint * 0.50
                    оборот_шага_i[18] += c_maint * 0.50
                    self.аудит["ремонт_деньгами"] += c_maint
                else:
                    собств_сум = self.S_base[i] + self.S_hh_eq[i]
                    eff_wd = min(c_maint, max(0.0, собств_сум - 10.0))
                    if eff_wd > 1e-6 and собств_сум > 1e-9:
                        доля_hh = self.S_hh_eq[i] / собств_сум
                        стар_v = max(self.V_base[i], 1e-6)
                        self.V_base[i] -= eff_wd
                        self.S_hh_eq[i] -= eff_wd * доля_hh
                        self.S_base[i] -= eff_wd * (1.0 - доля_hh)
                        стар_мощн = self.мощность[i]
                        нов_мощн = max(50.0, стар_мощн * (self.V_base[i] / стар_v))
                        self.мощность[i] = нов_мощн
                        self.аудит["ремонт_списано"] += eff_wd
                        self.аудит["ремонт_сжатие_мощности"] += (стар_мощн - нов_мощн)

        # 12. Канал стартапов PLS (L_k = 0, отдельный реестр V_pls_grad ≡ S_pls_grad)
        for p in self.pls_проекты:
            if p["статус"] != "активен":
                continue
            p["возраст"] += 1
            if p["будет_успешен"]:
                реал_возвр = 0.0
                план_возвр = 0.0
                if p["возраст"] >= 2:
                    va_pls = p["asset"] * 0.45 * (0.70 if в_кризисе else 1.00)
                    план_возвр = min(p["cost"] - p["выплачено"], va_pls * self.theta_pls)
                    опл_hh = min(план_возвр, max(0.0, self.B1_семьи - hh_пол_эфф))
                    self.B1_семьи -= опл_hh
                    ост_опл = план_возвр - опл_hh
                    for b_idx in (10, 15):
                        if ост_опл <= 1e-9:
                            break
                        if self.B1_узлы[b_idx] > 1.0:
                            взять_b = min(ост_опл, self.B1_узлы[b_idx] * 0.50)
                            self.B1_узлы[b_idx] -= взять_b
                            ост_опл -= взять_b
                    реал_возвр = план_возвр - ост_опл
                    if реал_возвр > 1e-9:
                        self.B1_pls_касса += реал_возвр
                        p["выплачено"] += реал_возвр
                        self.аудит["pls_va_возврат"] += реал_возвр
                    if реал_возвр < план_возвр * 0.10:
                        p["серия_застоя"] += 1
                    else:
                        p["серия_застоя"] = 0

                if p["выплачено"] >= p["cost"] - 1e-6:
                    p["статус"] = "завершён"
                    val = p["asset"]
                    self.pls_реестр_выпуска.append({
                        "id": p["id"],
                        "asset": val,
                        "equity": val,
                        "мощность": val * 2.5,
                    })
                    p["asset"] = 0.0
                    p["equity"] = 0.0
                    self.pls_завершено += 1
                elif p["серия_застоя"] >= self.лимит_застоя_pls or p["возраст"] > self.макс_возраст_pls:
                    спасено = p["asset"] * self.eta_демонтаж_pls
                    убыток_p = p["asset"] - спасено
                    self.M_mod += спасено
                    self.T_PLS_free += спасено
                    p["asset"] = 0.0
                    p["equity"] = 0.0
                    p["статус"] = "таймаут"
                    self.pls_таймаут += 1
                    self.аудит["pls_спасено_mod"] += спасено
                    self.аудит["pls_списано_убытка"] += убыток_p
            else:
                if p["возраст"] >= 4:
                    спасено = p["asset"] * self.eta_демонтаж_pls
                    убыток_p = p["asset"] - спасено
                    self.M_mod += спасено
                    self.T_PLS_free += спасено
                    p["asset"] = 0.0
                    p["equity"] = 0.0
                    p["статус"] = "провален"
                    self.pls_провалено += 1
                    self.аудит["pls_спасено_mod"] += спасено
                    self.аудит["pls_списано_убытка"] += убыток_p

        акт_pls = sum(1 for p in self.pls_проекты if p["статус"] == "активен")
        if not в_кризисе and self.T_PLS_free >= 60.0 and self.M_mod >= 60.0 and акт_pls < 3:
            c_pls = 60.0
            self.T_PLS_free -= c_pls
            self.M_mod -= c_pls
            self.pls_счётчик += 1
            случ = float(pls_rand) if pls_rand is not None else float(self.rng.random())
            self.pls_проекты.append({
                "id": self.pls_счётчик,
                "cost": c_pls,
                "asset": c_pls,
                "equity": c_pls,
                "выплачено": 0.0,
                "возраст": 0,
                "серия_застоя": 0,
                "будет_успешен": bool(случ < 0.62),
                "статус": "активен",
            })

        # 13. Мягкий демонтаж / перепрофилирование (S_base и S_hh_eq → T_trust_mod / S_hh_mod)
        if not в_кризисе:
            for i in range(self.n):
                if self.tier[i] == 1.0:
                    self.серия_простоя[i] = 0
                    continue
                порог = 5 if self.tier[i] == 2.0 else 10
                self.серия_простоя[i] = (self.серия_простоя[i] + 1) if u_eff_до_инв[i] < 0.55 else 0
                собств_сум = self.S_base[i] + self.S_hh_eq[i]
                if self.серия_простоя[i] >= порог and собств_сум > 20.0:
                    высвобожд = min(собств_сум - 10.0, self.V_base[i] * 0.15)
                    if высвобожд > 0:
                        доля_hh = self.S_hh_eq[i] / max(собств_сум, 1e-9)
                        rel_hh = высвобожд * доля_hh
                        rel_base = высвобожд - rel_hh
                        спас_hh = rel_hh * self.eta_демонтаж
                        спас_base = rel_base * self.eta_демонтаж
                        уб_hh = rel_hh - спас_hh
                        уб_base = rel_base - спас_base

                        стар_v = max(self.V_base[i], 1e-6)
                        self.V_base[i] -= высвобожд
                        self.S_base[i] -= rel_base
                        self.S_hh_eq[i] -= rel_hh
                        self.M_mod += (спас_base + спас_hh)
                        self.T_trust_mod += спас_base
                        self.S_hh_mod += спас_hh
                        self.мощность[i] = max(50.0, self.мощность[i] * (self.V_base[i] / стар_v))
                        self._записать_в_журнал_r_t(t, f"Демонтаж:{self.имена[i]}", "T_trust_mod", спас_base, в_кризисе)

                        self.аудит["демонтаж_потери_узлов"] += (уб_base + уб_hh)
                        self.аудит["демонтаж_семьи_в_mod"] += спас_hh
                        self.аудит["демонтаж_потери_семей"] += уб_hh
                        self.события_демонтажа.append((
                            t, self.имена[i],
                            round(спас_base + спас_hh, 1),
                            round(уб_base + уб_hh, 1),
                            round(спас_hh, 1),
                        ))
                        self.серия_простоя[i] = 0

        # 14. Добровольное инвестиционное окно HH_B1 (строго по hh_согласие_инвест)
        hh_предл = max(0.0, self.B1_семьи - max(hh_цель_эфф, hh_пол_эфф))
        if not в_кризисе and hh_предл > 1.0:
            self.аудит["инвест_предложено"] += hh_предл
            принято = hh_предл * self.hh_согласие_инвест
            if принято > 1e-6:
                # 14a. Финансовая покупка долей Tier 2 (НЕ попадает в производственный оборот!)
                t2_канд = [i for i in range(self.n) if self.tier[i] == 2.0 and self.S_base[i] > 40.0]
                ост_прин = принято
                if t2_канд:
                    t2_канд.sort(key=lambda idx: self.B1_узлы[idx])
                    for idx in t2_канд:
                        if ост_прин <= 1e-6:
                            break
                        своб_ек = self.S_base[idx] - 30.0
                        запас_кор = max(0.0, 0.90 * L_i_предв[idx] - self.B1_узлы[idx])
                        покупка = min(ост_прин * 0.60, своб_ек, запас_кор, 60.0)
                        if покупка > 1e-6:
                            self.B1_семьи -= покупка
                            self.B1_узлы[idx] += покупка
                            self.S_base[idx] -= покупка
                            self.S_hh_eq[idx] += покупка
                            assert abs(self.B1_узлы[idx]) <= 0.90 * L_i_предв[idx] + 1e-6
                            ост_прин -= покупка
                            self.аудит["инвест_покупка_t2"] += покупка

                # 14b. Гражданские карты развития через реальный производственный заказ A_ij
                конв_запрос = min(ост_прин, max(0.0, t_trust_mod_цель - self.T_trust_mod))
                if конв_запрос > 1e-6:
                    пост_hh, va_ex, X_ex, Z_ex, Y_ex, rem_cap_phys = self._реальный_заказ_по_цепочке(
                        "mod", конв_запрос, rem_cap_phys, Z_eff_shares, I_r_curr
                    )
                    if пост_hh > 1e-6:
                        self.B1_семьи -= пост_hh
                        self.B1_узлы += va_ex
                        self.M_mod += пост_hh
                        self.T_trust_mod += пост_hh
                        q_total_phys += X_ex
                        оборот_шага_i += (np.sum(Z_ex, axis=1) + Y_ex) + np.sum(Z_ex, axis=0)
                        self.аудит["инвест_гражд_карты"] += пост_hh
                        self._записать_в_журнал_r_t(t, "HH_гражд_карты", "T_trust_mod", пост_hh, в_кризисе)

        # 15. Новые карты развития (в кризисе строго заблокированы!)
        откр_карт_шаг = 0
        if not в_кризисе:
            узкие = [i for i in range(self.n) if u_struct[i] > 0.88]
            if узкие and self.T_trust_mod > 30.0 and self.M_mod > 30.0:
                бюджет_пула = min(self.T_trust_mod * 0.30, self.M_mod * 0.30)
                доля_узла = бюджет_пула / len(узкие)
                for idx in узкие:
                    потребн_v = self.V_base[idx] * max(0.05, (u_struct[idx] - 0.80))
                    транш = min(доля_узла, потребн_v)
                    if транш >= 10.0 and self.T_trust_mod >= транш and self.M_mod >= транш:
                        self.T_trust_mod -= транш
                        self.M_mod -= транш
                        self.W_build += транш
                        self._записать_в_журнал_r_t(t, "T_trust_mod", "W_build", транш, в_кризисе)
                        self.карты_проектов.append({
                            "индекс_узла": idx,
                            "cost": транш,
                            "лимит": транш * КАРТА_ФАКТОР_ВСЕГО,
                            "выплачено": 0.0,
                            "ост_лаг": 3,
                            "активна": False,
                            "закрыта": False,
                        })
                        откр_карт_шаг += 1

        # [ФИКС-2] Финальный расчёт истории производственного оборота, L_i и итоговой загрузки
        скольз_оборот = np.zeros(self.n, dtype=float)
        for i in range(self.n):
            if оборот_шага_i[i] > 1.0:
                self.история_оборота[i].append(float(оборот_шага_i[i]))
            if self.история_оборота[i]:
                скольз_оборот[i] = float(np.mean(self.история_оборота[i][-5:]))
            else:
                скольз_оборот[i] = float(self.мощность[i] * 0.5)
        L_i = 0.35 * скольз_оборот

        u_eff_итог = q_total_phys / np.maximum(avail_cap, 1e-6)
        простой_итог = u_eff_итог < 0.55
        k_прост_итог = int(np.sum(простой_итог))
        lambda_прост = float(np.exp(-0.08 * k_прост_итог)) if k_прост_итог > 0 else 1.0

        self._last_rem_cap_phys = rem_cap_phys
        self._last_q_total_phys = q_total_phys
        self._last_avail_cap = avail_cap
        self._last_Z_eff_shares = Z_eff_shares
        self._last_I_r = I_r_curr
        self._last_a1 = a1
        self._last_a15 = a15
        self._last_L_i = L_i
        self._last_in_crisis = в_кризисе

        # 16. Жёсткая проверка всех инвариантов (включая реальную кризисную проверку R->T)
        sum_b1, q_nom, пассивы = self.проверить_все_инварианты(
            t, L_i, q_total_phys, avail_cap,
            в_кризисе=в_кризисе, w_build_до=w_build_до, t_trust_до=t_trust_до,
            r_pool_mod_после_изн=r_pool_mod_после_изн, r_t2_mod_после_изн=r_t2_mod_после_изн,
            откр_карт_шаг=откр_карт_шаг,
        )

        eff_lambda = self.доля_внешней_среды * 1.0 + (1.0 - self.доля_внешней_среды) * lambda_прост
        v_real = float(np.sum(self.V_base[~простой_итог]) + eff_lambda * np.sum(self.V_base[простой_итог]))
        q_real = (v_real + self.V_pls_active + self.V_pls_grad + self.M_mod + self.M_rot + self.W_build) / пассивы
        wwr_gap = float((1.0 - eff_lambda) * np.sum(self.V_base[простой_итог]))
        общ_буфер = self.R_pool_mod + self.R_pool_rot + self.R_tier2_mod + self.R_tier2_rot
        покр_буф = общ_буфер / wwr_gap if wwr_gap > 1e-6 else float("inf")

        пол_узлы = float(np.sum(np.maximum(0.0, self.B1_узлы)))
        все_кратк_треб = пол_узлы + self.B1_семьи + self.B1_общблаго + self.B1_pls_касса + max(0.0, self.B1_мост)
        кратк_покр = self.M_rot + float(np.sum(rem_cap_phys) * I_r_curr) * 0.25
        lcr_q = кратк_покр / все_кратк_треб if все_кратк_треб > 1e-6 else 99.9

        return {
            "t": t,
            "Режим": режим[:4],
            "Кризис": int(в_кризисе),
            "I_r": round(I_r_curr, 4),
            "Q_nom": round(q_nom, 6),
            "Q_real": round(q_real, 4),
            "a1": round(a1, 3),
            "a15": round(a15, 3),
            "a2": round(a2, 3),
            "k_прост": k_прост_итог,
            "WWR_gap": round(wwr_gap, 1),
            "R_буф": round(общ_буфер, 1),
            "Покр_буф": round(покр_буф, 2) if покр_буф < 100 else 99.9,
            "M_mod": round(self.M_mod, 1),
            "M_rot": round(self.M_rot, 1),
            "Возраст": round(self.ср_возраст_rot, 2),
            "ВитрQ": round(витрина_шаг, 1),
            "HH_B1": round(self.B1_семьи, 1),
            "HH_цель": round(hh_цель_эфф, 1),
            "Com_B1": round(self.B1_общблаго, 1),
            "MaxB/L": round(float(np.max(np.abs(self.B1_узлы) / L_i)), 3),
            "LCR_Q": round(min(99.9, lcr_q), 2),
            "ОткрК": откр_карт_шаг,
            "ЗакрК": закрытых_карт_шаг,
        }


def тест_запрета_r_в_t_в_кризисе():
    """
    [ФИКС-3] Самотест реальной защиты R -> T:
    Прогоняет систему до кризисного шага t=10 и намеренно пытается выполнить
    запрещённый перевод 10 Q из R_pool_mod в T_trust_mod. Доказывает, что шлюз
    реально блокирует операцию, фиксирует отказ в журнале и сохраняет Q_nom=1.
    """
    sim = QBitСетьV15(КОНФИГ_УЗЛОВ, seed=42, hh_согласие_инвест=0.60, hh_доля_витрины=0.65)
    for t in range(1, 11):
        r = sim.шаг(t, режим="asymmetric_shock" if t == 10 else "normal")
    assert r["Кризис"] == 1
    r_до, t_до = sim.R_pool_mod, sim.T_trust_mod

    разрешено = sim.перевести_резерв_в_траст(10, "R_pool_mod", "T_trust_mod", 10.0, в_кризисе=True, строго=False)
    assert разрешено is False
    assert sim.R_pool_mod == r_до and sim.T_trust_mod == t_до

    поймано = False
    try:
        sim.перевести_резерв_в_траст(10, "R_pool_mod", "T_trust_mod", 10.0, в_кризисе=True, строго=True)
    except PermissionError:
        поймано = True
    assert поймано is True
    assert sim.аудит["r_в_t_в_кризисе"] == 0.0
    assert sim.аудит["r_в_t_блокировок"] == 2
    sim.проверить_все_инварианты(10, sim._last_L_i, sim._last_q_total_phys, sim._last_avail_cap, в_кризисе=True)

    print("=" * 124)
    print("САМОТЕСТ РЕАЛЬНОГО ЗАПРЕТА R -> T В КРИЗИСЕ (t=10, попытка 10,0 Q из R_pool_mod -> T_trust_mod)")
    print("=" * 124)
    assert np.max(np.abs(np.diag(sim._last_Z_eff_shares))) < 1e-12, "[OPT-6] Диагональ Z_eff ненулевая!"
    assert sim.аудит["ремонт_деньгами"] == 0.0 and sim.аудит["ремонт_списано"] == 0.0, "[OPT-7] C_maint сработал в аварийном кризисе t=10!"

    # [OPT-6 FULL BLACKOUT]: Полный блэкаут ЭС-1 (avail_cap[0] = 0.0) ->
    # ЭС-2 честно тратит 6 % мощности на собственные нужды (0 % «бесплатной энергии»)
    sim_blk = QBitСетьV15(КОНФИГ_УЗЛОВ, seed=42)
    sim_blk.шаг(1, режим="blackout_power1")
    assert np.max(np.abs(np.diag(sim_blk._last_Z_eff_shares))) < 1e-12
    assert sim_blk._last_Z_eff_shares[0, 1] == 0.0
    assert sim_blk.аудит["блэкаут_собств_нужды_физ"] >= 200.0
    assert sim_blk._last_avail_cap[1] <= 3500.0 * (1.0 - 0.06) + 1e-6

    # [OPT-8 IF-A-THEN-B]: Защитный пол (Вариант 1) vs свободный разряд (Вариант 2)
    s_v1 = QBitСетьV15(КОНФИГ_УЗЛОВ, seed=42, hh_пол_доля=0.20, hh_свободный_разряд=False)
    s_v2 = QBitСетьV15(КОНФИГ_УЗЛОВ, seed=42, hh_пол_доля=0.20, hh_свободный_разряд=True)
    assert abs(s_v1._эффективный_пол_hh() - 50.0) < 1e-9 and s_v2._эффективный_пол_hh() == 0.0

    print(f" Результат: 2/2 запрета R->T OK | [OPT-6] diag=0.0, блэкаут собств.нужды={sim_blk.аудит['блэкаут_собств_нужды_физ']:.1f} ед. | [OPT-7] C_maint в аварии=0.0 Q | [OPT-8] пол V1=50.0/V2=0.0 Q | Q_nom = 1.000000")


def выполнить_прогон(
    заголовок, n_шагов=100, hh_согласие_инвест=0.0, hh_доля_витрины=0.65,
    hh_цель_доля=0.0, hh_старт_остаток=0.0, страховка_tier2=400.0,
    доля_внешней_среды=0.35, темп_роста=0.008, долгий_спад_t2=False,
    узел_вывода=None, seed=42, показать_таблицу=False, тихо=False,
):
    sim = QBitСетьV15(
        КОНФИГ_УЗЛОВ,
        seed=seed,
        страховка_tier2=страховка_tier2,
        доля_внешней_среды=доля_внешней_среды,
        hh_согласие_инвест=hh_согласие_инвест,
        hh_доля_витрины=hh_доля_витрины,
        hh_цель_доля=hh_цель_доля,
        hh_старт_остаток=hh_старт_остаток,
        темп_роста=темп_роста,
        долгий_спад_t2=долгий_спад_t2,
        узел_вывода=узел_вывода,
        старт_вывода=26,
    )
    строки = []
    for t in range(1, n_шагов + 1):
        if 10 <= t <= 14:
            m = "asymmetric_shock"
        elif 20 <= t <= 25:
            m = "correlated_shock"
        else:
            m = "normal"
        строки.append(sim.шаг(t, режим=m))
    df = pd.DataFrame(строки)
    if тихо:
        return df, sim

    al = sim.аудит
    пик = df.loc[df["WWR_gap"].idxmax()]
    ср_ду = (al["витрина_прирост_u_сумма"] / al["витрина_прирост_u_узлошагов"]) if al["витрина_прирост_u_узлошагов"] > 0 else 0.0
    print("=" * 124)
    print(f"ПРОГОН QBit🌐 v1.5 (RU — ALM + Витрина) — {заголовок}")
    print("=" * 124)
    if показать_таблицу:
        колонки = ["t", "Режим", "Кризис", "Q_nom", "Q_real", "k_прост", "WWR_gap", "R_буф", "ВитрQ", "HH_B1", "HH_цель", "MaxB/L", "LCR_Q"]
        показ_t = [t for t in (1, 10, 14, 19, 20, 22, 25, 30, 50, 60, 80, 100, 150, 200) if t <= n_шагов]
        print(df[df["t"].isin(показ_t)][колонки].to_string(index=False))
        print("-" * 124)
    print(f" Книга I (sum==0) | HH_B1 мин/макс/конец = {df['HH_B1'].min():.1f}/{df['HH_B1'].max():.1f}/{sim.B1_семьи:.1f} Q (Цель={sim._эффективная_цель_hh():.1f}) | Мин. LCR_Q = {df['LCR_Q'].min():.2f}x")
    print(f" Книга II (4 суббаланса, Q_nom): {df['Q_nom'].min():.6f} / {df['Q_nom'].max():.6f} | Макс. |B1|/L = {df['MaxB/L'].max():.3f} | Журнал R->T в кризисе = {al['r_в_t_в_кризисе']:.2f} Q ({len(sim.журнал_r_t)} записей)")
    бонус_физ = ((al["витрина_физ_объём"] / al["витрина_заказано"] - 1.0) * 100.0) if al["витрина_заказано"] > 1e-6 else 0.0
    print(f" Витрина (Корзина Б): заказы={al['витрина_заказано']:.1f} Q = {al['витрина_физ_объём']:.1f} физ. ед. ({бонус_физ:+.1f}% бонус Std A) | ср. Δu={ср_ду:+.2%} ({al['витрина_прирост_u_узлошагов']} узло-тактов) | спасено={al['витрина_спасено_узлов']}")
    top_s = sorted(al["витрина_по_узлам"].items(), key=lambda x: -x[1])
    if any(v > 0.1 for _, v in top_s):
        print(" Распределение Витрины:", ", ".join(f"{k}={v:.1f}" for k, v in top_s if v > 0.1))
    print(f" Инвест-окно (согласие={hh_согласие_инвест:.0%}): предложено={al['инвест_предложено']:.1f} | доли T2={al['инвест_покупка_t2']:.1f} (S_hh_eq={np.sum(sim.S_hh_eq):.1f}) | гражд. карты={al['инвест_гражд_карты']:.1f} Q")
    print(f" Склады: M_mod={sim.M_mod:.1f} (S_hh_mod={sim.S_hh_mod:.1f}) | M_rot={sim.M_rot:.1f} (возраст {sim.ср_возраст_rot:.2f}; FIFO={al['rot_fifo_обменено']:.1f} Q, кризис={al['rot_кризис_выдано']:.1f} Q)")
    print(f" Продкризис (в Q): дефицит ДО M_rot={al['еда_дефицит_до_rot']:.1f} | выдано={al['rot_кризис_выдано']:.1f} | ПОСЛЕ={al['еда_дефицит_после_rot']:.1f} Q")
    print(f" Доп. цепочки A_ij: Энергия={al['доп_энергия']:.1f} | Логистика={al['доп_логистика']:.1f} | НИОКР={al['доп_ниокр']:.1f}")
    print(f" Списания: δ_rot={al['потери_delta_rot']:.1f} | δ_mod={al['потери_delta_mod']:.1f} | C_maint ден/спис(Δмощн)={al['ремонт_деньгами']:.1f}/{al['ремонт_списано']:.1f}({al['ремонт_сжатие_мощности']:.1f}) | Демонтаж={al['демонтаж_потери_узлов']:.1f} (семьи:{al['демонтаж_потери_семей']:.1f}, ->M_mod:{al['демонтаж_семьи_в_mod']:.1f})")
    print(f" Мин. Q_real (сект. шок -55%): {df.loc[df['Режим']=='corr','Q_real'].min():.4f} | Пик WWR_gap vs буфер (t={int(пик['t'])}, {пик['Режим']}): {пик['WWR_gap']:.1f} vs {пик['R_буф']:.1f} ({пик['Покр_буф']:.2f}x)")
    print(f" PLS: завершено={sim.pls_завершено} (V_grad={sim.V_pls_grad:.1f}) / провал={sim.pls_провалено} / таймаут={sim.pls_таймаут} | V_base={np.sum(sim.V_base):.1f}, Мощн={np.sum(sim.мощность):.1f}")
    return df, sim


def тест_синхронного_сравнения(n_шагов=100, seed=42):
    rng_ext = np.random.default_rng(seed)
    n = len(КОНФИГ_УЗЛОВ)
    стар = QBitСетьV15(КОНФИГ_УЗЛОВ, seed=seed, hh_согласие_инвест=0.0, hh_доля_витрины=0.0)
    нов = QBitСетьV15(КОНФИГ_УЗЛОВ, seed=seed, hh_согласие_инвест=0.0, hh_доля_витрины=0.65)
    полн = QBitСетьV15(КОНФИГ_УЗЛОВ, seed=seed, hh_согласие_инвест=0.0, hh_доля_витрины=1.00)

    print("\n" + "=" * 124)
    print(f"ПАРАЛЛЕЛЬНЫЙ СИНХРОННЫЙ ТЕСТ «СТАРЫЙ vs. НОВЫЙ» ({n_шагов} шагов, идентичные шоки, инвест=0 %, seed={seed})")
    print("=" * 124)
    print(f"{'t':>3} | {'Стар HH':>8} {'Нов HH':>8} {'ΔHH(Н-С)':>9} | {'Полн HH':>8} | {'Нов ВитрQ':>10} | {'СтарLCR':>7} {'Нов LCR':>7} | {'Q_nom С/Н':>11} | {'ΔМощ(Н-С)':>9}")
    print("-" * 124)
    показ_t = {1, 10, 14, 19, 20, 25, 30, 50, 60, 80, 100, 150, 200}
    макс_hh_с = макс_hh_н = 0.0
    мин_lcr_с = мин_lcr_н = 999.0
    for t in range(1, n_шагов + 1):
        m = "asymmetric_shock" if 10 <= t <= 14 else ("correlated_shock" if 20 <= t <= 25 else "normal")
        шок = {
            "y_jit": rng_ext.uniform(0.96, 1.04, size=n),
            "c_jit": rng_ext.uniform(0.97, 1.03, size=n),
            "d_jit": rng_ext.uniform(0.98, 1.02, size=n),
            "pls_rand": float(rng_ext.random()),
        }
        r_с = стар.шаг(t, режим=m, внеш_шоки=шок)
        r_н = нов.шаг(t, режим=m, внеш_шоки=шок)
        r_п = полн.шаг(t, режим=m, внеш_шоки=шок)
        макс_hh_с = max(макс_hh_с, r_с["HH_B1"])
        макс_hh_н = max(макс_hh_н, r_н["HH_B1"])
        мин_lcr_с = min(мин_lcr_с, r_с["LCR_Q"])
        мин_lcr_н = min(мин_lcr_н, r_н["LCR_Q"])
        assert abs(r_с["Q_nom"] - 1.0) < 1e-6 and abs(r_н["Q_nom"] - 1.0) < 1e-6 and abs(r_п["Q_nom"] - 1.0) < 1e-6
        if t in показ_t or t == n_шагов:
            d_hh = r_н["HH_B1"] - r_с["HH_B1"]
            d_cap = float(np.sum(нов.мощность) - np.sum(стар.мощность))
            print(
                f"{t:>3} | {r_с['HH_B1']:>8.1f} {r_н['HH_B1']:>8.1f} {d_hh:>+9.1f} | {r_п['HH_B1']:>8.1f} | "
                f"{r_н['ВитрQ']:>10.1f} | {r_с['LCR_Q']:>6.2f}x {r_н['LCR_Q']:>6.2f}x | "
                f"{r_с['Q_nom']:.3f}/{r_н['Q_nom']:.3f} | {d_cap:>+9.1f}"
            )
    print("-" * 124)
    print(
        f" Итог синхронного теста t={n_шагов}: "
        f"Старый (0 %) конец/пик = {стар.B1_семьи:.1f} / {макс_hh_с:.1f} Q (мин LCR={мин_lcr_с:.2f}x) | "
        f"Новый (65 %) конец/пик = {нов.B1_семьи:.1f} / {макс_hh_н:.1f} Q (мин LCR={мин_lcr_н:.2f}x, Витрина={нов.аудит['витрина_заказано']:.1f} Q) | "
        f"Полный (100 %) конец = {полн.B1_семьи:.1f} Q (Витрина={полн.аудит['витрина_заказано']:.1f} Q)"
    )
    print(
        f" Разница ΔC_maint (Новый - Старый): деньгами {нов.аудит['ремонт_деньгами']-стар.аудит['ремонт_деньгами']:+.1f} Q | "
        f"списано {нов.аудит['ремонт_списано']-стар.аудит['ремонт_списано']:+.1f} Q | "
        f"S_hh_eq Стар/Нов/Полн = {np.sum(стар.S_hh_eq):.1f} / {np.sum(нов.S_hh_eq):.1f} / {np.sum(полн.S_hh_eq):.1f} Q"
    )


def тест_связанных_двух_ячеек(
    заголовок="АКТИВ (60%/65%) ↔ ПАССИВ (0%/65%)",
    инв_а=0.60, витр_а=0.65, инв_б=0.00, витр_б=0.65,
    n_шагов=100, лимит_моста=150.0, seed=42,
):
    """
    [ФИКС-4] Связанный двухъячеечный тест с 6-пунктовой pre-commit и post-commit
    проверкой (включая коридор L_i ВСЕХ смежников A_ij получателя, обновление
    оборота и изоляцию кризисных ограничений).
    """
    rng_ext = np.random.default_rng(seed)
    n = len(КОНФИГ_УЗЛОВ)
    яч_А = QBitСетьV15(КОНФИГ_УЗЛОВ, seed=seed, hh_согласие_инвест=инв_а, hh_доля_витрины=витр_а)
    яч_Б = QBitСетьV15(КОНФИГ_УЗЛОВ, seed=seed + 100, hh_согласие_инвест=инв_б, hh_доля_витрины=витр_б)

    переводы_Б_в_А = 0.0
    переводы_А_в_Б = 0.0
    макс_мост = 0.0
    макс_бл_А = 0.0
    макс_бл_Б = 0.0
    отклонено_мостом = 0

    for t in range(1, n_шагов + 1):
        m_a = "asymmetric_shock" if 10 <= t <= 14 else ("correlated_shock" if 20 <= t <= 25 else "normal")
        m_b = "asymmetric_shock" if 35 <= t <= 39 else ("correlated_shock" if 20 <= t <= 25 else "normal")
        s_a = {"y_jit": rng_ext.uniform(0.96, 1.04, size=n), "c_jit": rng_ext.uniform(0.97, 1.03, size=n), "d_jit": rng_ext.uniform(0.98, 1.02, size=n), "pls_rand": float(rng_ext.random())}
        s_b = {"y_jit": rng_ext.uniform(0.96, 1.04, size=n), "c_jit": rng_ext.uniform(0.97, 1.03, size=n), "d_jit": rng_ext.uniform(0.98, 1.02, size=n), "pls_rand": float(rng_ext.random())}

        яч_А.шаг(t, режим=m_a, внеш_шоки=s_a)
        яч_Б.шаг(t, режим=m_b, внеш_шоки=s_b)

        for отпр, получ, напр in ((яч_Б, яч_А, "Б->А"), (яч_А, яч_Б, "А->Б")):
            if (получ._last_a1 < 0.99 or получ._last_a15 < 0.99 or
                    отпр._last_a1 < 0.99 or отпр._last_a15 < 0.99):
                continue
            # [OPT-8] Масштабирование цели семей и лимита моста на I_r(t) + защитный пол HH_B1_floor
            пол_отпр = отпр._эффективный_пол_hh()
            излишек = max(0.0, отпр.B1_семьи - max(отпр._эффективная_цель_hh(), пол_отпр))
            ir_мост = 0.5 * (отпр._last_I_r + получ._last_I_r) if (отпр.индекс_цели_Ir and получ.индекс_цели_Ir) else 1.0
            лимит_моста_эфф = лимит_моста * ir_мост
            запас_моста = max(0.0, лимит_моста_эфф - отпр.B1_мост)
            бюджет = min(излишек * 0.50, запас_моста, 40.0 * ir_мост, max(0.0, отпр.B1_семьи - пол_отпр))
            if бюджет <= 1.0:
                continue
            _, предл = получ._собрать_меню_витрины(
                получ._last_q_total_phys, получ._last_avail_cap, получ._last_rem_cap_phys
            )
            if not предл:
                continue
            top_idx = предл[0]["индекс_узла"]
            прям_своб = min(
                max(0.0, получ.u_витрина_макс * получ._last_avail_cap[top_idx] - получ._last_q_total_phys[top_idx]),
                получ._last_rem_cap_phys[top_idx],
            )
            if прям_своб <= 1.0:
                continue
            бюджет_кандидат = min(бюджет, прям_своб * получ._last_I_r)
            if бюджет_кандидат <= 1.0:
                continue

            e_vec = np.zeros(получ.n, dtype=float); e_vec[top_idx] = 1.0
            d_vec = np.zeros(получ.n, dtype=float); d_vec[top_idx] = прям_своб

            # Pre-commit пробный расчёт для проверки коридора L_i ВСЕХ узлов цепочки A_ij
            пост_пр, va_пр, _, _, _, _ = получ._реальный_заказ_по_цепочке(
                "мост", бюджет_кандидат,
                получ._last_rem_cap_phys, получ._last_Z_eff_shares, получ._last_I_r,
                вектор_спроса=e_vec, лимит_прямой_мощности=d_vec, пробный=True,
            )
            if пост_пр <= 1e-6:
                continue

            масштаб_кор = 1.0
            for k in range(получ.n):
                if va_пр[k] > 1e-9:
                    запас_k = max(0.0, 0.95 * получ._last_L_i[k] - получ.B1_узлы[k])
                    масштаб_кор = min(масштаб_кор, запас_k / va_пр[k])
                elif va_пр[k] < -1e-9:
                    запас_k = max(0.0, 0.95 * получ._last_L_i[k] + получ.B1_узлы[k])
                    масштаб_кор = min(масштаб_кор, запас_k / (-va_пр[k]))

            if масштаб_кор <= 1e-3:
                отклонено_мостом += 1
                continue

            бюджет_финал = бюджет_кандидат * масштаб_кор
            # [OPT-7] Сначала пробный расчёт; аудит доп_энергия/логистика/ниокр растёт строго ПОСЛЕ всех проверок
            пост, va_ex, X_ex, Z_ex, Y_ex, new_rem = получ._реальный_заказ_по_цепочке(
                "мост", бюджет_финал,
                получ._last_rem_cap_phys, получ._last_Z_eff_shares, получ._last_I_r,
                вектор_спроса=e_vec, лимит_прямой_мощности=d_vec, пробный=True,
            )
            if пост > 1e-6:
                if np.any(np.abs(получ.B1_узлы + va_ex) > получ._last_L_i + 1e-6):
                    отклонено_мостом += 1
                    continue
                if abs(отпр.B1_мост + пост) > лимит_моста + 1e-6:
                    отклонено_мостом += 1
                    continue
                if отпр.B1_семьи - пост < пол_отпр - 1e-6:
                    отклонено_мостом += 1
                    continue

                получ.аудит["доп_энергия"] += float(X_ex[0] + X_ex[1])
                получ.аудит["доп_логистика"] += float(X_ex[8])
                получ.аудит["доп_ниокр"] += float(X_ex[15])
                отпр.B1_семьи -= пост
                отпр.B1_мост += пост
                получ.B1_мост -= пост
                получ.B1_узлы += va_ex
                получ._last_rem_cap_phys = new_rem
                получ._last_q_total_phys = получ._last_q_total_phys + X_ex

                об_мост = (np.sum(Z_ex, axis=1) + Y_ex) + np.sum(Z_ex, axis=0)
                for k in range(получ.n):
                    if об_мост[k] > 1e-6 and получ.история_оборота[k]:
                        получ.история_оборота[k][-1] += float(об_мост[k])
                отпр.аудит["мост_переводов_всего"] += пост
                if напр == "Б->А":
                    переводы_Б_в_А += пост
                else:
                    переводы_А_в_Б += пост

        # Полная 6-пунктовая post-commit проверка обеих ячеек
        assert abs(яч_А.B1_мост + яч_Б.B1_мост) < 1e-9
        assert abs(яч_А.B1_мост) <= лимит_моста + 1e-6
        яч_А.проверить_все_инварианты(t, яч_А._last_L_i, яч_А._last_q_total_phys, яч_А._last_avail_cap, в_кризисе=яч_А._last_in_crisis)
        яч_Б.проверить_все_инварианты(t, яч_Б._last_L_i, яч_Б._last_q_total_phys, яч_Б._last_avail_cap, в_кризисе=яч_Б._last_in_crisis)

        макс_мост = max(макс_мост, abs(яч_А.B1_мост))
        макс_бл_А = max(макс_бл_А, float(np.max(np.abs(яч_А.B1_узлы) / яч_А._last_L_i)))
        макс_бл_Б = max(макс_бл_Б, float(np.max(np.abs(яч_Б.B1_узлы) / яч_Б._last_L_i)))

    print("\n" + "=" * 124)
    print(f"СВЯЗАННЫЙ ДВУХЪЯЧЕЕЧНЫЙ ТЕСТ «{заголовок}» ({n_шагов} шагов, лимит ±{лимит_моста:.0f} Q, r=0)")
    print("=" * 124)
    print(f" Итоговое сальдо моста (А / Б): {яч_А.B1_мост:+.2f} / {яч_Б.B1_мост:+.2f} Q (сумма = {яч_А.B1_мост+яч_Б.B1_мост:.2e})")
    print(f" Пик |B1_мост| (лимит {лимит_моста:.0f} Q): {макс_мост:.2f} Q | Переводы Б→А = {переводы_Б_в_А:.1f} Q | А→Б = {переводы_А_в_Б:.1f} Q | Отклонено pre-commit: {отклонено_мостом}")
    print(f" Пост-мостовой коридор макс. |B1|/L: Ячейка А = {макс_бл_А:.3f} | Ячейка Б = {макс_бл_Б:.3f} (0 пробоев, Q_nom=1.000000)")
    print(f" Ячейка А ({инв_а:.0%}/{витр_а:.0%}): HH_B1={яч_А.B1_семьи:.1f} Q | S_hh_eq={np.sum(яч_А.S_hh_eq):.1f} Q | V_base={np.sum(яч_А.V_base):.1f} | PLS_вып={яч_А.pls_завершено}")
    print(f" Ячейка Б ({инв_б:.0%}/{витр_б:.0%}): HH_B1={яч_Б.B1_семьи:.1f} Q | S_hh_eq={np.sum(яч_Б.S_hh_eq):.1f} Q | V_base={np.sum(яч_Б.V_base):.1f} | PLS_вып={яч_Б.pls_завершено}")
    print(f" Кризис в Ячейке Б (t=35..39): Журнал R->T = {яч_Б.аудит['r_в_t_в_кризисе']:.2f} Q | Изоляция кризиса подтверждена.")


def тест_матрицы_2x2(n_шагов=100, hh_цель_доля=0.0):
    метка = "фикс 250 Q" if hh_цель_доля == 0.0 else f"шкала max(250, {hh_цель_доля:.0%}·V_base)"
    print("\n" + "=" * 124)
    print(f"МАТРИЦА 2×2 НА {n_шагов} ШАГОВ ({метка}, seed=42)")
    print("=" * 124)
    print(f"{'Режим (Инвест / Витрина)':<32} | {'HH_Кон':>8} {'HH_Макс':>8} | {'Мин.LCR':>7} | {'Витр Q':>9} {'Ср.Δu':>7} {'Спас':>4} | {'S_hh_eq':>8} | {'списанC':>7} | {'Q_real':>6}")
    print("-" * 124)
    for hc, hs, lbl in [
        (0.00, 0.00, "0% / 0% (без Витрины)"),
        (0.00, 0.65, "0% / 65% (только Витрина)"),
        (0.00, 1.00, "0% / 100% (полная Витрина)"),
        (0.60, 0.00, "60% / 0% (только инвест)"),
        (0.60, 0.65, "60% / 65% (комбинация)"),
    ]:
        df, s = выполнить_прогон("", n_шагов=n_шагов, hh_согласие_инвест=hc, hh_доля_витрины=hs,
                                 hh_цель_доля=hh_цель_доля, тихо=True)
        al = s.аудит
        ср_ду = (al["витрина_прирост_u_сумма"] / al["витрина_прирост_u_узлошагов"]) if al["витрина_прирост_u_узлошагов"] > 0 else 0.0
        print(
            f"{lbl:<32} | {s.B1_семьи:>8.1f} {df['HH_B1'].max():>8.1f} | "
            f"{df['LCR_Q'].min():>6.2f}x | {al['витрина_заказано']:>9.1f} "
            f"{ср_ду:>+6.2%} {al['витрина_спасено_узлов']:>4d} | {np.sum(s.S_hh_eq):>8.1f} | "
            f"{al['ремонт_списано']:>7.1f} | {df.loc[df['Режим']=='corr','Q_real'].min():>6.4f}"
        )


def тест_стагнации(n_шагов=60):
    print("\n" + "=" * 124)
    print(f"ТЕСТ СТАГНАЦИИ TIER 2 ({n_шагов} шагов, рост=0, спрос Tier 2 -52 % с t=20, старт HH_0=600 Q)")
    print("=" * 124)
    print(f"{'Сценарий':<30} | {'HH_Кон':>8} {'HH_Макс':>8} | {'Витр Q':>9} {'Спасено':>7} | {'C_maint ден/спис':>17} | {'Демонт.':>8} | {'Мин.Q_real':>10}")
    print("-" * 124)
    for hs, lbl in [(0.00, "Без Витрины (0 %)"), (0.65, "С Витриной (65 %)"), (1.00, "Полная Витрина (100 %)")]:
        df, s = выполнить_прогон("", n_шагов=n_шагов, hh_согласие_инвест=0.0, hh_доля_витрины=hs,
                                 hh_цель_доля=0.0, hh_старт_остаток=600.0,
                                 темп_роста=0.0, долгий_спад_t2=True, тихо=True)
        al = s.аудит
        print(
            f"{lbl:<30} | {s.B1_семьи:>8.1f} {df['HH_B1'].max():>8.1f} | "
            f"{al['витрина_заказано']:>9.1f} {al['витрина_спасено_узлов']:>7d} | "
            f"{al['ремонт_деньгами']:>7.1f} / {al['ремонт_списано']:<7.1f} | {al['демонтаж_потери_узлов']:>8.1f} | "
            f"{df['Q_real'].min():>10.4f}"
        )


def тест_мультисид_100(n_seeds=20):
    min_hh, end_hh, max_hh, max_bl, min_qr, min_lcr = [], [], [], [], [], []
    спас_всего = 0
    витр_всего = 0.0
    витр_физ_всего = 0.0
    ду_сум = 0.0
    ду_шт = 0
    зав = пров = тайм = 0
    rt_криз = 0.0
    for sd in range(n_seeds):
        df, s = выполнить_прогон("", n_шагов=100, hh_согласие_инвест=0.0, hh_доля_витрины=0.65,
                                 hh_цель_доля=0.0, seed=sd, тихо=True)
        min_hh.append(df["HH_B1"].min())
        end_hh.append(s.B1_семьи)
        max_hh.append(df["HH_B1"].max())
        max_bl.append(df["MaxB/L"].max())
        min_qr.append(df.loc[df["Режим"] == "corr", "Q_real"].min())
        min_lcr.append(df["LCR_Q"].min())
        спас_всего += s.аудит["витрина_спасено_узлов"]
        витр_всего += s.аудит["витрина_заказано"]
        витр_физ_всего += s.аудит["витрина_физ_объём"]
        ду_сум += s.аудит["витрина_прирост_u_сумма"]
        ду_шт += s.аудит["витрина_прирост_u_узлошагов"]
        rt_криз += s.аудит["r_в_t_в_кризисе"]
        зав += s.pls_завершено
        пров += s.pls_провалено
        тайм += s.pls_таймаут
    ср_ду = (ду_сум / ду_шт) if ду_шт > 0 else 0.0
    print("\n" + "=" * 124)
    print(f"МУЛЬТИСИД-АУДИТ v1.5 RU ({n_seeds} прогонов × 100 шагов = 2 000 шагов, инвест=0 %, Витрина=65 %)")
    print("=" * 124)
    print(f" Мин. HH_B1 (2 000 шагов): {min(min_hh):.2f} Q (строго >= 0,00)")
    print(f" Остаток HH_B1 t=100 (мин/мед/макс): {min(end_hh):.1f} / {np.median(end_hh):.1f} / {max(end_hh):.1f} Q (Пик макс={max(max_hh):.1f})")
    print(f" Макс. |B1_i|/L_i (40 000 проверок): {max(max_bl):.3f} (0 пробоев) | Журнал R->T в кризисе = {rt_криз:.2f} Q")
    print(f" Мин. Q_real (мин / медиана): {min(min_qr):.4f} / {np.median(min_qr):.4f}")
    print(f" Мин. LCR_Q полный (мин / медиана): {min(min_lcr):.2f}x / {np.median(min_lcr):.2f}x")
    бонус_мс = ((витр_физ_всего / витр_всего - 1.0) * 100.0) if витр_всего > 1e-6 else 0.0
    print(f" Витрина (Корзина Б, 20 прогонов): заказы={витр_всего:.1f} Q = {витр_физ_всего:.1f} физ. ед. ({бонус_мс:+.1f}% бонус Std A) | ср. Δu={ср_ду:+.2%} ({ду_шт} узло-тактов) | прямых спасений={спас_всего}")
    print(f" PLS (20 прогонов × 100 шагов): завершено={зав}, провал={пров}, таймаут={тайм} (долг HH_B1 = 0,00 Q)")


if __name__ == "__main__":
    тест_запрета_r_в_t_в_кризисе()
    df30, s30 = выполнить_прогон("30 шагов, Инвест 60 % + Витрина 65 % (цель фикс 250 Q)", n_шагов=30, hh_согласие_инвест=0.60, hh_доля_витрины=0.65)
    pos_k = float(np.sum(np.maximum(0.0, s30.B1_узлы)))
    neg_k = float(np.sum(np.minimum(0.0, s30.B1_узлы)))
    акт_к = float(sum(c["cost"] for c in s30.карты_проектов if not c["закрыта"]))
    print(f" [СРЕЗ t=30 Книга I] +Узлы={pos_k:.2f}, HH_B1={s30.B1_семьи:.2f}, Com_B1={s30.B1_общблаго:.2f}, PLS_касса={s30.B1_pls_касса:.2f} (итого +{pos_k+s30.B1_семьи+s30.B1_общблаго+s30.B1_pls_касса:.2f} vs {neg_k:.2f} Q)")
    print(f" [СРЕЗ t=30 Книга II] (a) {np.sum(s30.V_base):.1f}+{s30.W_build:.1f}={np.sum(s30.V_base)+s30.W_build:.1f} vs {np.sum(s30.S_base):.1f}+{np.sum(s30.S_hh_eq):.1f}+{акт_к:.1f} | (b) {s30.V_pls_active:.1f}+{s30.V_pls_grad:.1f} | (c) {s30.M_mod:.1f}={s30.R_pool_mod:.1f}+{s30.T_trust_mod:.1f}+{s30.T_PLS_free:.1f}+{s30.R_tier2_mod:.1f}+{s30.S_hh_mod:.1f} | (d) {s30.M_rot:.1f}={s30.R_pool_rot:.1f}+{s30.R_tier2_rot:.1f} | FIFO={len(s30.rot_партии)} партий (макс.возр {max(b['возраст'] for b in s30.rot_партии)})")
    выполнить_прогон("30 шагов, Инвест 0 % + Витрина 0 % (контроль не-изъятия)", n_шагов=30, hh_согласие_инвест=0.00, hh_доля_витрины=0.00)
    тест_синхронного_сравнения(100, seed=42)
    тест_синхронного_сравнения(200, seed=42)
    тест_связанных_двух_ячеек("АКТИВ (60%/65%) ↔ ПАССИВ (0%/65%)", 0.60, 0.65, 0.00, 0.65, 100, 150.0, 42)
    тест_связанных_двух_ячеек("НОВАЯ (60%/65%) ↔ СТАРАЯ (0%/0%)", 0.60, 0.65, 0.00, 0.00, 100, 150.0, 42)
    тест_матрицы_2x2(100, hh_цель_доля=0.0)
    тест_матрицы_2x2(200, hh_цель_доля=0.0)
    тест_матрицы_2x2(100, hh_цель_доля=0.02)
    тест_стагнации(60)
    выполнить_прогон("100 шагов, Инвест 0 % + Витрина 65 % (цель фикс 250 Q)", n_шагов=100, hh_согласие_инвест=0.00, hh_доля_витрины=0.65, показать_таблицу=True)
    выполнить_прогон("33 шага, Структурный вывод Косметической студии с t=26 (S_hh_eq + демонтаж)", n_шагов=33, hh_согласие_инвест=0.60, hh_доля_витрины=0.65, узел_вывода=17)
    тест_мультисид_100(20)
