from modeltranslation.translator import TranslationOptions, register

from .models import Choice, Course, CourseModule, Question, Quiz, Sequence, Webinar


@register(Course)
class CourseTranslationOptions(TranslationOptions):
    fields = ("title", "summary", "description", "objectives", "prerequisites", "image_alt")


@register(CourseModule)
class CourseModuleTranslationOptions(TranslationOptions):
    fields = ("title", "summary")


@register(Sequence)
class SequenceTranslationOptions(TranslationOptions):
    fields = ("title", "body")


@register(Quiz)
class QuizTranslationOptions(TranslationOptions):
    fields = ("title", "instructions")


@register(Question)
class QuestionTranslationOptions(TranslationOptions):
    fields = ("text", "explanation")


@register(Choice)
class ChoiceTranslationOptions(TranslationOptions):
    fields = ("text",)


@register(Webinar)
class WebinarTranslationOptions(TranslationOptions):
    fields = ("title", "summary", "description", "image_alt")
