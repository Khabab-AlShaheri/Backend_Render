from rest_framework import generics, permissions
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status
from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist
from django.db import transaction
# from iris_backend.api.apps import ApiConfig
from .apps import ApiConfig 

from .permissions import IsOwner
from .models import Patient, Diagnosis, ResetCode
# API لتغيير كلمة المرور بعد التحقق من الرمز
from django.contrib.auth import get_user_model
class ResetPasswordView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        email = request.data.get('email')
        code = request.data.get('code')
        new_password = request.data.get('new_password')
        if not all([email, code, new_password]):
            return Response({'error': 'يرجى إدخال البريد الإلكتروني، الرمز، وكلمة المرور الجديدة.'}, status=status.HTTP_400_BAD_REQUEST)
        # تحقق من وجود الرمز وصحته
        try:
            reset_code = ResetCode.objects.get(email=email, code=code)
        except ResetCode.DoesNotExist:
            return Response({'error': 'رمز التحقق غير صحيح أو البريد الإلكتروني غير صحيح.'}, status=status.HTTP_400_BAD_REQUEST)
        # تحقق من صلاحية الرمز
        if not reset_code.is_valid():
            reset_code.delete()
            return Response({'error': 'انتهت صلاحية رمز التحقق.'}, status=status.HTTP_400_BAD_REQUEST)
        # تغيير كلمة المرور
        User = get_user_model()
        try:
            user = User.objects.get(email=email)
        except User.DoesNotExist:
            return Response({'error': 'المستخدم غير موجود.'}, status=status.HTTP_404_NOT_FOUND)
        user.set_password(new_password)
        user.save()
        # حذف الرمز بعد الاستخدام
        reset_code.delete()
        return Response({'message': 'تم تغيير كلمة المرور بنجاح.'}, status=status.HTTP_200_OK)
from .serializers import UserSerializer, PatientSerializer, DiagnosisSerializer,LoginSerializer

from django.core.mail import send_mail
from django.utils import timezone
import random


# 1. عرض لإنشاء حساب جديد

# API لإرسال رمز إعادة تعيين كلمة المرور
class SendResetCodeView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        email = request.data.get('email')
        if not email:
            return Response({'error': 'يرجى إدخال البريد الإلكتروني.'}, status=status.HTTP_400_BAD_REQUEST)
        # تحقق من وجود المستخدم
        from django.contrib.auth import get_user_model
        User = get_user_model()
        if not User.objects.filter(email=email).exists():
            return Response({'error': 'البريد الإلكتروني غير مسجل.'}, status=status.HTTP_404_NOT_FOUND)
        # إنشاء رمز تحقق عشوائي
        code = str(random.randint(100000, 999999))
        expires = timezone.now() + timezone.timedelta(minutes=10)
        ResetCode.objects.create(email=email, code=code, expires_at=expires)
        # إرسال البريد (يجب ضبط إعدادات البريد في settings.py)
        send_mail(
            'رمز إعادة تعيين كلمة المرور',
            f'رمز التحقق الخاص بك هو: {code}',
            settings.EMAIL_HOST_USER,
            [email],
            fail_silently=False,
        )
        return Response({'message': 'تم إرسال رمز التحقق إلى بريدك الإلكتروني.'}, status=status.HTTP_200_OK)
class RegisterView(generics.CreateAPIView):
    serializer_class = UserSerializer
    permission_classes = [permissions.AllowAny] # أي شخص يمكنه إنشاء حساب

class LoginView(generics.GenericAPIView):
    """
    View مخصص لتسجيل الدخول.
    """
    serializer_class = LoginSerializer
    permission_classes = [permissions.AllowAny]

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(serializer.data, status=status.HTTP_200_OK)
# 2. عرض لإدارة المرضى (قائمة وإضافة)
class PatientListView(generics.ListCreateAPIView):
    serializer_class = PatientSerializer
    permission_classes = [permissions.IsAuthenticated] # فقط المستخدمون المسجلون يمكنهم الوصول

    def get_queryset(self):
        # إرجاع المرضى الخاصين بالطبيب الحالي فقط
        return Patient.objects.filter(doctor=self.request.user).prefetch_related('diagnoses')

    def perform_create(self, serializer):
        # عند إنشاء مريض جديد، قم بتعيين الطبيب تلقائيًا
        serializer.save(doctor=self.request.user)
        
    def get_serializer_context(self):
        # تمرير 'request' إلى المحول للسماح بالوصول إلى المستخدم
        return {'request': self.request} 
    
    
class SyncAllDataView(APIView):
    """
    نقطة نهاية لإرجاع كل بيانات المستخدم (المرضى والتشخيصات) دفعة واحدة.
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, *args, **kwargs):
        user = request.user
        
        # جلب كل المرضى مع تشخيصاتهم باستخدام prefetch_related لتحسين الأداء
        patients_queryset = Patient.objects.filter(doctor=user).prefetch_related('diagnoses')
        
        # استخدام PatientSerializer لإعداد البيانات
        # نستخدم many=True لأن لدينا قائمة من المرضى
        serializer = PatientSerializer(patients_queryset, many=True, context={'request': request})
        
        # إرجاع البيانات كقائمة من المرضى، وكل مريض يحتوي على قائمة تشخيصاته
        return Response(serializer.data, status=status.HTTP_200_OK)    
    
# 3. عرض لتفاصيل مريض معين (عرض، تحديث، حذف)
class PatientDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = PatientSerializer
    permission_classes = [permissions.IsAuthenticated,IsOwner]
    
    def get_queryset(self):
        return  Patient.objects.filter(doctor=self.request.user).prefetch_related('diagnoses')
    
    def perform_destroy(self, instance):
        """
        نقوم هنا بحذف الصور المرفقة في التشخيصات أولًا ثم نحذف المريض.
        """
        # بداية بتحديد كل التشخيصات المرتبطة بالمريض
        diagnoses = instance.diagnoses.all()

        # حذف صور التشخيصات المرتبطة بالمريض
        for diagnosis in diagnoses:
            if diagnosis.iris_image:
                try:
                    # حذف الملف الفعلي من النظام
                    diagnosis.iris_image.delete(save=False)
                except ObjectDoesNotExist:
                    pass
        
        # بعد حذف الصور، نحذف التشخيصات نفسها
        diagnoses.delete()

        # الآن يمكننا حذف المريض نفسه
        super().perform_destroy(instance)
    # class PatientDetailView(generics.RetrieveUpdateDestroyAPIView):
    #     serializer_class = PatientSerializer
    #     permission_classes = [permissions.IsAuthenticated, IsOwner]
        
    #     def get_queryset(self):
    #         return Patient.objects.filter(doctor=self.request.user).prefetch_related('diagnoses')
    
# العرض الرئيسي والمحدث
class DiagnoseView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, *args, **kwargs):
        # 1. استلام البيانات من تطبيق Flutter
        # لاحظ استخدام request.POST بدلاً من request.data للوصول إلى الحقول
        # عند استخدام multipart/form-data
        patient_name = request.POST.get('patient_name')
        patient_age = request.POST.get('patient_age')
        image_file = request.FILES.get('iris_image')

        # 2. التحقق من صحة المدخلات
        if not all([patient_name, patient_age, image_file]):
            return Response(
                {'error': 'patient_name, patient_age, and iris_image are required.'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        try:
            patient_age_int = int(patient_age)
        except (ValueError, TypeError):
            return Response({'error': 'patient_age must be a valid integer.'}, status=status.HTTP_400_BAD_REQUEST)

        # 3. منطق "Get or Create" للمريض
        # هذا هو قلب التحديث: البحث عن المريض أو إنشاؤه في خطوة واحدة
        patient, created = Patient.objects.get_or_create(
            doctor=request.user,
            name=patient_name,
            defaults={'age': patient_age_int}
        )
        
        # (اختياري) تحديث العمر إذا كان المريض موجودًا بالفعل ولكن العمر تغير
        if not created and patient.age != patient_age_int:
            patient.age = patient_age_int
            patient.save()

        # 4. تشغيل نموذج ONNX للتشخيص
        try:
            pipeline = ApiConfig.DIAGNOSIS_PIPELINE
            result, confidence_ratio = pipeline.run(image_file)
            notes = "تم التشخيص على الخادم باستخدام خط أنابيب من نموذجين."
            
             # --- ترجمة النتيجة إلى العربية بطريقة أكثر أمانًا ---
            translation_map = {
                'diabetic': 'مصاب',
                'non-diabetic': 'غير مصاب'
            }
            # استخدم .get() مع قيمة افتراضية لتجنب الأخطاء إذا كانت النتيجة غير متوقعة
            result_ar = translation_map.get(result, result)
        except Exception as e:
            # logger.error(...)
            print(f"PIPELINE FAILED: {e}")
            return Response({'error': 'فشل خط أنابيب التشخيص في معالجة الصورة.'}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        # 5. إنشاء وحفظ سجل التشخيص في قاعدة البيانات
            # إنشاء وحفظ سجل التشخيص
        diagnosis = Diagnosis.objects.create(
            patient=patient,
            iris_image=image_file,
            results=result_ar, # حفظ النتيجة بالعربية
            ratio=confidence_ratio,
            note=notes
        )

        # 6. إرجاع نتيجة التشخيص إلى تطبيق Flutter
        serializer = DiagnosisSerializer(diagnosis, context={'request': request})
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class ServerDiagnosisHistoryView(generics.ListAPIView):
    """
    عرض لإرجاع قائمة التشخيصات التي تمت على الخادم لمريض معين.
    يتم تحديد المريض عن طريق اسمه.
    """
    serializer_class = DiagnosisSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        # 1. الحصول على اسم المريض من الـ query parameters
        # الرابط سيبدو هكذا: /api/diagnoses/history/?patient_name=Ahmed%20Ali
        patient_name = self.request.query_params.get('patient_name', None)

        if patient_name is None:
            # إذا لم يتم توفير اسم المريض، أرجع قائمة فارغة
            return Diagnosis.objects.none()
        
        # 2. جلب جميع التشخيصات للمريض المحدد الذي يخص الطبيب الحالي
        queryset = Diagnosis.objects.filter(
            patient__doctor=self.request.user,
            patient__name=patient_name
        ).order_by('-diagnosis_date') # الترتيب من الأحدث إلى الأقدم
        
        return queryset

class UserProfileView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        serializer = UserSerializer(request.user)
        return Response(serializer.data)
