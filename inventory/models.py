from django.db import models

from core.models import TimeStampedModel


class Inventory(TimeStampedModel):
    class Status(models.TextChoices):
        IN_STOCK = "in_stock", "In Stock"
        LOW_STOCK = "low_stock", "Low Stock"
        OUT_OF_STOCK = "out_of_stock", "Out of Stock"

    food_item = models.OneToOneField("food.FoodItem", on_delete=models.CASCADE, related_name="inventory")
    quantity = models.PositiveIntegerField(default=0)
    minimum_stock = models.PositiveIntegerField(default=5)
    status = models.CharField(max_length=15, choices=Status.choices, default=Status.OUT_OF_STOCK, db_index=True)

    class Meta:
        verbose_name_plural = "inventory"
        ordering = ["food_item__name"]

    def __str__(self):
        return f"{self.food_item.name}: {self.quantity}"

    def refresh_status(self):
        if self.quantity == 0:
            self.status = self.Status.OUT_OF_STOCK
        elif self.quantity <= self.minimum_stock:
            self.status = self.Status.LOW_STOCK
        else:
            self.status = self.Status.IN_STOCK

    def save(self, *args, **kwargs):
        self.refresh_status()
        if "update_fields" in kwargs and kwargs["update_fields"] is not None:
            kwargs["update_fields"] = set(kwargs["update_fields"]) | {"status"}
        super().save(*args, **kwargs)

    @property
    def is_low_stock(self):
        return self.status == self.Status.LOW_STOCK
