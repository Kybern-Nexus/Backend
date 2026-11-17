"""Backfill only unambiguous state labels, never exact store coordinates.

This repair protects fresh installs. The original revision wrote centroid pins
without provenance; already-applied databases require the documented read-only
coordinate audit and merchant confirmation, not automatic coordinate deletion.
"""

from alembic import op

revision = "c03a20261117a"
down_revision = "c02j20261114e"
branch_labels = depends_on = None


def upgrade():
    # Fixed migration snapshot of bounded aliases; independent of future app
    # models/helpers. Explicit state and coordinate values remain untouched.
    op.execute(r"""
        WITH aliases(state, pattern) AS (
            VALUES
            ('Abia', '\m(umuahia|abia|aba)\M'),
            ('Adamawa', '\m(adamawa)\M'),
            ('Akwa Ibom', '\m(ikot\ ekpene|akwa\ ibom|eket|uyo)\M'),
            ('Anambra', '\m(anambra|onitsha|nnewi|awka)\M'),
            ('Bauchi', '\m(bauchi)\M'),
            ('Bayelsa', '\m(bayelsa)\M'),
            ('Benue', '\m(makurdi|otukpo|benue|gboko)\M'),
            ('Borno', '\m(borno)\M'),
            ('Cross River', '\m(cross\ river|calabar|ikang)\M'),
            ('Delta', '\m(effurun|ughelli|sapele|agbor|asaba|delta|warri)\M'),
            ('Ebonyi', '\m(ebonyi)\M'),
            ('Edo', '\m(benin\ city|ekpoma|auchi|benin|urubi|edo)\M'),
            ('Ekiti', '\m(ado\ ekiti|ado\-ekiti|ekiti|ikole)\M'),
            ('Enugu', '\m(independence\ layout|nsukka|enugu|ogui)\M'),
            ('FCT', '\m(gwarinpa|asokoro|maitama|abuja|garki|kubwa|lugbe|jabi|wuse|apo|fct)\M'),
            ('Gombe', '\m(gombe)\M'),
            ('Imo', '\m(okigwe|owerri|orlu|imo)\M'),
            ('Jigawa', '\m(jigawa)\M'),
            ('Kaduna', '\m(kafanchan|kaduna|zaria)\M'),
            ('Kano', '\m(nassarawa|fagge|dala|kano)\M'),
            ('Katsina', '\m(katsina)\M'),
            ('Kebbi', '\m(kebbi)\M'),
            ('Kogi', '\m(kogi)\M'),
            ('Kwara', '\m(ilorin|kwara|offa)\M'),
            ('Lagos', '\m(victoria\ island|amuwo\ odofin|amuwo\-odofin|maryland|surulere|badagry|gbagada|ikorodu|festac|oshodi|agege|alaba|apapa|ikeja|ikoyi|lagos|lekki|ajah|yaba|epe|vi)\M'),
            ('Nasarawa', '\m(nasarawa)\M'),
            ('Niger', '\m(niger)\M'),
            ('Ogun', '\m(abeokuta|sagamu|ibafo|ijebu|mowe|ogun|ota)\M'),
            ('Ondo', '\m(akure|ikare|idre|ondo|ore|owo)\M'),
            ('Osun', '\m(ile\-ife|osogbo|ilesa|osun|ede|ife)\M'),
            ('Oyo', '\m(ogbomoso|bodija|ibadan|iseyin|dugbe|saki|oyo)\M'),
            ('Plateau', '\m(plateau|bukuru|jos)\M'),
            ('Rivers', '\m(port\ harcourt|obio\-akpor|rivers|bonny|diobu|eleme|phc)\M'),
            ('Sokoto', '\m(sokoto)\M'),
            ('Taraba', '\m(taraba)\M'),
            ('Yobe', '\m(yobe)\M'),
            ('Zamfara', '\m(zamfara)\M')
        ), matches AS (
            SELECT s.id, min(a.state) AS state
            FROM stores AS s
            JOIN aliases AS a
              ON concat_ws(' ', s.location, s.address) ~* a.pattern
            WHERE s.discovery_state IS NULL
            GROUP BY s.id
            HAVING count(DISTINCT a.state) = 1
        )
        UPDATE stores AS s SET discovery_state = matches.state
        FROM matches
        WHERE s.id = matches.id AND s.discovery_state IS NULL
    """)


def downgrade():
    # Derived labels cannot be distinguished from later merchant confirmations.
    # Keep current facts; this revision introduced no schema to remove.
    pass
