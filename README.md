# BiznesPro — tadbirkorlar uchun boshqaruv tizimi

Biznes sohasiga moslashadigan web dastur: ishlab chiqarish, savdo/do'kon, ta'lim, xizmat ko'rsatish, umumiy ovqatlanish, qishloq xo'jaligi.

- Ro'yxatdan o'tish: biznes nomi, biznes turi, Gmail, parol + Gmail'ga keladigan 6 xonali kod
- Har kirishda Gmail kodi bilan tasdiqlash, parolni Gmail kodi orqali tiklash
- Har soha uchun alohida dizayn va bo'limlar (ombor, sotuv, ishlab chiqarish, o'quvchilar, buyurtmalar ...)
- Ombor qoldig'i, qarzlar va kirim-chiqim avtomatik hisoblanadi
- O'tgan oyga nisbatan o'sish foizi (oy tugamagan bo'lsa — bir xil kunlar bo'yicha), 12 oylik grafik, maqsad va prognoz, ABC tahlil, strategiyalar
- CSV (Excel) eksport

## Ishga tushirish

```bash
pip install -r requirements.txt
cp .env.example .env          # Gmail SMTP sozlamalari (ixtiyoriy)
flask --app run seed-demo     # ixtiyoriy: har soha uchun demo biznes (parol: Demo1234)
python run.py                 # http://localhost:5000
```

`.env` da `MAIL_USERNAME` va `MAIL_PASSWORD` (Google "App password") berilmasa, dastur test rejimida ishlaydi va kodni ekranda ko'rsatadi.
Haqiqiy foydalanish uchun Gmail sozlamalarini albatta kiriting.

## Testlar

```bash
python -m pytest
```
