ХОТФИКС bikini-horrors для телефона (FNF 0.8.8 / 0.8.9)

1) Вылет "Could not load spritesheet for note style: bh-default"
   Папку bikini-horrors из архива скопируй поверх mods/bikini-horrors
   (с заменой). Добавится только файл:
     mods/bikini-horrors/_merge/data/notestyles/bh-default.json
   Он ничего не удаляет из мода: просто даёт скину нот bh-default
   подсветку длинных нот из обычной игры, которой у мода нет.

2) Вылет шейдера (Error compiling fragment shader, "uniform int quality")
   + оптимизация под телефон.
   Найди в mods/bikini-horrors/ .frag-файл, где есть строка
   "uniform int quality;", и замени его содержимое на bloom.frag
   (имя старого файла не меняй).
