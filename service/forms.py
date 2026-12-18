from django import forms

from .catalog import CARDS, SERVICES, kopecks, name_case
from .models import Master


class Amount(forms.CharField):
    def __init__(self, label):
        super().__init__(label=label, widget=forms.TextInput(attrs={"inputmode": "decimal"}))

    def clean(self, value):
        try:
            return kopecks(super().clean(value))
        except ValueError as exc:
            raise forms.ValidationError(str(exc)) from exc


class Bill(forms.Form):
    labor = Amount("Работа, руб.")
    materials = Amount("Материалы и покупки, руб.")
    note = forms.CharField(label="Комментарий к смете", max_length=300, required=False)

    def clean(self):
        data = super().clean()
        if data.get("labor") == data.get("materials") == 0:
            raise forms.ValidationError("Итоговая сумма должна быть больше нуля.")
        data["note"] = " ".join(data.get("note", "").split())
        return data


class Card(forms.Form):
    card = forms.ChoiceField(
        label="Учебная карта",
        required=False,
        choices=[(n, "Карта •• " + n if n else "Без карты") for n in CARDS],
    )
    daily_limit = Amount("Дневной лимит, руб.")


class NewMaster(forms.Form):
    name = forms.CharField(label="Имя и фамилия", max_length=70)
    genitive = forms.CharField(
        label="Имя в родительном падеже",
        max_length=100,
        required=False,
        widget=forms.TextInput(attrs={"placeholder": "Можно оставить пустым"}),
    )
    category = forms.ChoiceField(label="Специализация", choices=[(n, n) for n in SERVICES])

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        if any(m.name.casefold() == name.casefold() for m in Master.objects.filter(dismissed=False)):
            raise forms.ValidationError(
                "Такой мастер уже есть. Уточните имя, например добавьте отчество."
            )
        return name

    def clean(self):
        data = super().clean()
        if "name" in data:
            data["genitive"] = " ".join(data.get("genitive", "").split()) or name_case(data["name"])
        return data
