from django.db.models.signals import post_save
from django.dispatch import receiver
from apps.accounts.models import Branch
from .models import MenuItem, BranchInventory


@receiver(post_save, sender=Branch)
def create_inventory_for_new_branch(sender, instance, created, **kwargs):
    """
    When a new Branch is created, create BranchInventory rows
    for every existing active MenuItem with stock=0.
    """
    if not created:
        return

    active_items = MenuItem.objects.filter(is_active=True)
    inventories = [
        BranchInventory(
            menu_item=item,
            branch=instance,
            current_stock=0,
            reorder_level=10,
            max_stock=500,
            price_override=None,
            is_available=True,
        )
        for item in active_items
    ]
    BranchInventory.objects.bulk_create(inventories, ignore_conflicts=True)


@receiver(post_save, sender=MenuItem)
def create_inventory_for_new_item(sender, instance, created, **kwargs):
    """
    When a new MenuItem is created, create BranchInventory rows
    for every existing Branch.
    """
    if not created:
        return

    from apps.accounts.models import Branch
    active_branches = Branch.objects.filter(is_active=True)
    inventories = [
        BranchInventory(
            menu_item=instance,
            branch=branch,
            current_stock=0,
            reorder_level=10,
            max_stock=500,
            price_override=None,
            is_available=True,
        )
        for branch in active_branches
    ]
    BranchInventory.objects.bulk_create(inventories, ignore_conflicts=True)