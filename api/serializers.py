from rest_framework import serializers
from .models import User, Patient, Diagnosis

from django.contrib.auth import authenticate
from rest_framework_simplejwt.tokens import RefreshToken

class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ['id', 'username', 'email', 'password']
        extra_kwargs = {'password': {'write_only': True}}
        fields = ['id', 'username', 'email']

    def create(self, validated_data):
        user = User.objects.create_user(**validated_data)
        return user

class LoginSerializer(serializers.Serializer):
    """
    Serializer مخصص لتسجيل الدخول باستخدام البريد الإلكتروني وكلمة المرور.
    """
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)
    access = serializers.CharField(read_only=True)
    refresh = serializers.CharField(read_only=True)
     # إضافة حقول بيانات المستخدم
    user_id = serializers.IntegerField(read_only=True)
    username = serializers.CharField(read_only=True)
    
    def validate(self, data):
        email = data.get('email')
        password = data.get('password')

        # استخدام دالة authenticate من Django للتحقق من بيانات الاعتماد
        user = authenticate(request=self.context.get('request'), email=email, password=password)

        if not user:
            raise serializers.ValidationError("لا يمكن تسجيل الدخول ببيانات الاعتماد المقدمة.")
        
        # إذا كانت بيانات الاعتماد صحيحة، قم بإنشاء التوكنات
        refresh = RefreshToken.for_user(user)
        
        # إضافة بيانات المستخدم إلى الرد  
        # self.user_data = UserSerializer(user).data
        
        return {
            'email': user.email,
            'access': str(refresh.access_token),
            'refresh': str(refresh),
            'user_id': user.id, 
            'username': user.username, 
        }
class DiagnosisSerializer(serializers.ModelSerializer):
    # لجعل رابط الصورة كاملاً في الـ JSON
    iris_image_url = serializers.ImageField(source='iris_image', read_only=True)

    class Meta:
        model = Diagnosis
        fields = ['id', 'patient', 'iris_image', 'iris_image_url', 'results', 'ratio', 'note', 'diagnosis_date']
        read_only_fields = ['results', 'ratio', 'note', 'diagnosis_date'] # هذه الحقول يتم إنشاؤها بواسطة الخادم


class PatientSerializer(serializers.ModelSerializer):
    # لعرض قائمة التشخيصات مع كل مريض
    diagnoses = DiagnosisSerializer(many=True, read_only=True)

    class Meta:
        model = Patient
        fields = ['id', 'doctor', 'name', 'age', 'created_at', 'diagnoses']
        read_only_fields = ['doctor'] # يتم تحديد الطبيب تلقائيًا من المستخدم المسجل دخوله
        
            # التحقق على مستوى الحقل (Field-level validation)
    def validate_age(self, value):
        """
        التحقق من أن عمر المريض ضمن نطاق معقول.
        """
        if not (1 <= value <= 120):
            raise serializers.ValidationError("العمر يجب أن يكون بين 1 و 120 سنة.")
        return value

    # التحقق على مستوى الكائن (Object-level validation)
    def validate(self, data):
        """
        التحقق من عدم وجود مريض بنفس الاسم والعمر لنفس الطبيب.
        """
        doctor = self.context['request'].user
        name = data.get('name')
        
        # عند الإنشاء فقط (Create)
        if self.instance is None:
            if Patient.objects.filter(doctor=doctor, name=name).exists():
                raise serializers.ValidationError(
                    f"لديك بالفعل مريض مسجل بهذا الاسم: {name}"
                )
        return data