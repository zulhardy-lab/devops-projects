"""waste in the stock ledger

Revision ID: 0002_waste
Revises: 0001_initial
Create Date: 2026-12-19

Both columns are nullable: while a new version rolls out, pods of the old one still write stock movements
without them. The SQL is written out here, not imported from the models, which may change later.
"""
from alembic import op
import sqlalchemy as sa


revision = '0002_waste'
down_revision = '0001_initial'
branch_labels = None
depends_on = None

OLD_REASONS = "reason IN ('sale', 'simulated_sale', 'adjustment', 'import', 'received')"
NEW_REASONS = "reason IN ('sale', 'simulated_sale', 'adjustment', 'import', 'received', 'waste')"
WASTE_REASONS = "waste_reason IN ('expired', 'damaged', 'spilled', 'other')"
WASTE_FIELDS = (
    "(reason = 'waste' AND waste_reason IS NOT NULL AND unit_cost IS NOT NULL AND change < 0) "
    "OR (reason <> 'waste' AND waste_reason IS NULL AND unit_cost IS NULL)"
)


def upgrade():
    with op.batch_alter_table('stock_movements', schema=None) as batch_op:
        batch_op.add_column(sa.Column('waste_reason', sa.String(length=16), nullable=True))
        batch_op.add_column(sa.Column('unit_cost', sa.Numeric(precision=10, scale=2), nullable=True))
        batch_op.drop_constraint('ck_stock_movements_reason', type_='check')
        batch_op.create_check_constraint('ck_stock_movements_reason', NEW_REASONS)
        batch_op.create_check_constraint('ck_stock_movements_waste_reason', WASTE_REASONS)
        batch_op.create_check_constraint('ck_stock_movements_waste_fields', WASTE_FIELDS)


def downgrade():
    # Waste becomes an adjustment, with the reason kept in the note; what it cost is lost.
    op.execute(
        "UPDATE stock_movements SET note = substr('Waste (' || waste_reason || ')' || "
        "CASE WHEN note IS NULL OR note = '' THEN '' ELSE ': ' || note END, 1, 200), "
        "reason = 'adjustment', waste_reason = NULL, unit_cost = NULL WHERE reason = 'waste'"
    )
    with op.batch_alter_table('stock_movements', schema=None) as batch_op:
        batch_op.drop_constraint('ck_stock_movements_waste_fields', type_='check')
        batch_op.drop_constraint('ck_stock_movements_waste_reason', type_='check')
        batch_op.drop_constraint('ck_stock_movements_reason', type_='check')
        batch_op.create_check_constraint('ck_stock_movements_reason', OLD_REASONS)
        batch_op.drop_column('unit_cost')
        batch_op.drop_column('waste_reason')
