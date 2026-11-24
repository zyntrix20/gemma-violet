# OrbitOS — симулятор RTOS для умных часов в браузере

Один `index.html` (ванильный JS + Canvas, без зависимостей) + PWA-обвязка (`manifest.json`, `sw.js`, иконки).

## Запуск
- **Локально:** открыть `index.html` в браузере (всё работает, кроме офлайн-режима PWA).
- **С сервером:** `python3 -m http.server 8080` в этой папке → `http://localhost:8080`.
- **На телефоне:** раздать по Wi-Fi (`http://<IP-компьютера>:8080`), через `npx ngrok http 8080`,
  или выложить папку на GitHub Pages (Settings → Pages → Deploy from branch → папка `/watch-os` через корень или отдельную ветку).
- **PWA:** открыть по HTTPS → Chrome: «Установить» в шапке / меню «Добавить на гл. экран»; Safari: «Поделиться → На экран „Домой“».

## Модули в index.html
`0 утилиты · 1 KERNEL · 2 DRIVERS · 3 SYSTEM (задачи) · 4 UI · 5 APPS · 6 DEBUG · 7 MAIN LOOP`

## Как добавить задачу
```js
function* myTask(t) {
  for (;;) {
    const msg = yield sys.qRecv(Q.sensor, 500); // блокирующее ожидание с таймаутом
    yield sys.work(3);                          // 3 мс CPU (вытесняемо)
    yield sys.delay(1000);
  }
}
// в boot():
k.spawn('mytask', 2, '#38bdf8', myTask, 1024, 200);
```
## Как добавить приложение
Добавить объект `{ draw(g, now, dt), input(m) }` в `SCREENS`, пункт в `APPS` и родителя в `PARENT`.
