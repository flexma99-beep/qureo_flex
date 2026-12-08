
# FLEX VIP SOLVER

## محتويات المشروع
- `frontend/`: واجهة الموقع البيضاء العربية، مناسبة للموبايل والكمبيوتر.
- `backend/main.py`: API للحسابات، أكواد VIP، الطلبات، وحالة الخدمة.
- `backend/engine/`: محرك البوت وملفات قواعد الإجابات JSON.
- ملفات الجلسات الخاصة وقاعدة المستخدمين القديمة لم تُنسخ.

## مهم قبل التشغيل
1. تم حذف Telegram Bot Token المكشوف من نسخة المحرك. ألغِ الرمز القديم من BotFather وأنشئ رمزاً جديداً إذا كنت ستستخدم Telegram لاحقاً.
2. المحرك يستخدم تسجيل دخول الطالب إلى منصة Qureo/SPX ويرسل إجابات عبر واجهات المنصة الموجودة في البوت الأصلي. اختبره بحساب تجريبي تملكه أولاً.
3. لا تضع بيانات دخول الطلاب في ملفات ثابتة. الطلبات ترسل عبر HTTPS ويجب عدم تسجيل كلمة مرور الطالب في سجلات الخادم.
4. الكود `flexsolver01030` مُهيأ كـ VIP دائم افتراضياً. غيّره عبر متغير `OWNER_VIP_CODE` قبل الإطلاق إن رغبت.
5. هذه نسخة تحويل أولية؛ نجاح الاستضافة لا يثبت أن endpoints الخارجية للمنصة ما زالت تعمل. تغيّر API أو حماية المنصة قد يتطلب تحديث المحرك.

## تشغيل محلي
من مجلد `backend`:
```bash
python -m venv .venv
# Windows:
.venv\\Scripts\\activate
# Linux/macOS:
source .venv/bin/activate
pip install -r requirements.txt
set APP_SECRET=put-a-long-random-secret-here
set ADMIN_KEY=put-a-different-admin-secret-here
uvicorn main:app --host 127.0.0.1 --port 8000
```
افتح `frontend/config.js` واجعل `API_BASE` = `http://127.0.0.1:8000`.

## النشر
### Backend
انشر مجلد `backend` كخدمة Python على Render باستخدام `render.yaml` أو:
- Build: `pip install -r requirements.txt`
- Start: `uvicorn main:app --host 0.0.0.0 --port $PORT`
- اضبط `APP_SECRET` و`ADMIN_KEY` و`CORS_ORIGINS` في Environment.
- استخدم قرصاً دائماً أو قاعدة بيانات PostgreSQL للإنتاج؛ SQLite على نظام ملفات مؤقت قد تفقد بياناته عند إعادة النشر.

### Frontend
ارفع مجلد `frontend` إلى Cloudflare Pages كـ Static site.
عدّل `frontend/config.js` وضع رابط Render الحقيقي في `API_BASE`.
اجعل `CORS_ORIGINS` يساوي رابط موقع Cloudflare Pages.

## أكواد VIP
لوحة الإدارة داخل الموقع: أدخل `ADMIN_KEY` ثم اضغط إنشاء 5000 كود.
النتيجة تنزّل CSV:
- 2000 كود برصيد 1
- 2000 كود برصيد 5
- 1000 كود برصيد 10
الرصيد يخصم بعد نجاح العملية فقط. الكود يرتبط بأول حساب يفعّله.

## ملاحظات فنية مهمة
- واجهة Cloudflare تبقى مفتوحة إذا توقف Backend، وتعرض "الخدمة غير متوفرة".
- VIP يتجاوز قفل الطابور؛ المجاني يستخدم قفلاً واحداً لتسلسل التنفيذ.
- هذه النسخة تستخدم قفل Python داخل عملية واحدة. إذا شغّلت أكثر من instance للـ Backend، انقل إدارة الطابور إلى Redis/Celery أو قاعدة بيانات مشتركة.
- قبل الاستخدام الفعلي، اختبر المواد الثلاث، وحالات كلمة المرور الخاطئة، وفشل الاتصال، وإعادة تشغيل الخادم، واستهلاك أكواد VIP.
