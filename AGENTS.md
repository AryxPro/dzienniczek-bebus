# AGENTS.md — Dzienniczek Bebuś

Zasady obowiązujące przy rozwijaniu projektu:

1. **Podział odpowiedzialności AI vs kod:** AI rozpoznaje produkty, a kod deterministycznie liczy makroskładniki, WW i WBT.
2. **Priorytet użytkownika:** Gramatura podana przez użytkownika zawsze nadpisuje szacunek AI.
3. **Wzór na WW:** `WW = węglowodany przyswajalne / 10` (etykiety UE: nie odejmuj błonnika ponownie).
4. **Wzór na WBT:** `WBT = (białko * 4 + tłuszcz * 9) / 100`.
5. **Bezpieczeństwo medyczne:** Aplikacja nigdy nie sugeruje dawek insuliny.
6. **Weryfikacja przed zapisem:** Posiłek rozpoznany przez AI zapisujemy dopiero po weryfikacji przez użytkownika.
7. **Izolacja danych:** Każde dane użytkownika muszą być filtrowane po `user_id`.
8. **Sekrety i prywatność:** Sekrety przechowujemy wyłącznie w `.env`; do AI nie wysyłamy loginu ani diagnoz.
9. **Cele kaloryczne a zdrowie:** Profile z flagą zdrowotną nie dostają automatycznie wyliczonego celu kcal.
10. **Spójność wizualna:** Projekt interfejsu musi być zgodny z zasadami zapisanymi w [DESIGN.md](./DESIGN.md).
11. **Workflow git:** Po każdym zadaniu, gdy testy i build przechodzą, zrób commit i `git push` na `main`. Nigdy nie używaj `push --force` i nie commituj `.env`.
