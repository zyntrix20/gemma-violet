package com.serwxl.schedule9z

/**
 * A school subject with its name in both interface languages and its own colour
 * (a small dot next to the lesson in the widget, so a lesson is found at a glance).
 * Colours are mid-bright: they show on dark themes and on light pictures alike.
 */
enum class Subject(val kk: String, val ru: String, colorArgb: Long) {
    CLASS_HOUR("Сынып сағаты", "Классный час", 0xFF94A3B8),
    KAZAKH_LANGUAGE("Қазақ тілі", "Казахский язык", 0xFF38BDF8),
    KAZAKH_LITERATURE("Қазақ әдебиеті", "Казахская литература", 0xFF2DD4BF),
    KAZAKHSTAN_HISTORY("Қазақстан тарихы", "История Казахстана", 0xFFFBBF24),
    WORLD_HISTORY("Дүниежүзі тарихы", "Всемирная история", 0xFFD97706),
    RUSSIAN_LANGUAGE_LITERATURE("Орыс тілі мен әдебиеті", "Русский язык и литература", 0xFFF87171),
    FOREIGN_LANGUAGE("Шетел тілі", "Иностранный язык", 0xFFF472B6),
    ALGEBRA("Алгебра", "Алгебра", 0xFF818CF8),
    GEOMETRY("Геометрия", "Геометрия", 0xFFA78BFA),
    PHYSICS("Физика", "Физика", 0xFF3B82F6),
    CHEMISTRY("Химия", "Химия", 0xFF34D399),
    BIOLOGY("Биология", "Биология", 0xFFA3E635),
    GEOGRAPHY("География", "География", 0xFF4ADE80),
    INFORMATICS_AI("Информатика және ЖИ", "Информатика и ИИ", 0xFFE879F9),
    PHYSICAL_EDUCATION("Дене шынықтыру", "Физкультура", 0xFFFB923C),
    ART_WORK("Көркем еңбек", "Художественный труд", 0xFFFDE047),
    PERSONAL_SAFETY("Жеке қауіпсіздік", "Личная безопасность", 0xFFE11D48),
    LAW_AND_ORDER("Заң мен Тәртіп", "Закон и порядок", 0xFFA8A29E),
    LAW_BASICS("Құқық негіздері", "Основы права", 0xFFB45309);

    /** ARGB colour of the subject. */
    val color: Int = colorArgb.toInt()
}
