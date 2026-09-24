from rest_framework import serializers

from ..models import Tariff, TariffBracket


class TariffBracketSerializer(serializers.ModelSerializer):
    class Meta:
        model = TariffBracket
        fields = ["id", "tier_order", "lower_bound", "upper_bound", "rate"]


class TariffSerializer(serializers.ModelSerializer):
    classification_name = serializers.CharField(source="classification.name", read_only=True)
    brackets = TariffBracketSerializer(many=True, read_only=True)

    class Meta:
        model = Tariff
        fields = [
            "id",
            "name",
            "classification",
            "classification_name",
            "effective_date",
            "end_date",
            "base_charge",
            "description",
            "brackets",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]
