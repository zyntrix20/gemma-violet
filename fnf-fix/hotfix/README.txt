ХОТФИКС bikini-horrors для телефона (FNF 0.8.8 / 0.8.9)

1) Вылет "Could not load spritesheet for note style: bh-default"
   Папку bikini-horrors из архива скопируй поверх mods/bikini-horrors
   (с заменой). Добавится только файл:
     mods/bikini-horrors/_merge/data/notestyles/bh-default.json
   Он выключает подсветку длинных нот (hold cover) у скина bh-default:
   её картинки у мода нет, из-за этого игра и вылетала.
   Ноты мода не меняются, на телефоне меньше спрайтов = меньше лагов.
   Если раньше ставил старую версию хотфикса - просто замени файл.

2) Вылет шейдера (Error compiling fragment shader, "uniform int quality")
   + оптимизация под телефон.
   Найди в mods/bikini-horrors/ .frag-файл, где есть строка
   "uniform int quality;", и замени его содержимое на bloom.frag
   (имя старого файла не меняй).
