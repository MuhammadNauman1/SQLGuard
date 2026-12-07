package com.contoso.fulfillment;

import jakarta.persistence.*;

@Entity
@Table(name = "StockItems", schema = "inventory")
public class StockItem {
    @Id
    @Column(name = "StockItemId")
    private Integer id;

    @Column(name = "Sku", length = 20, nullable = false)
    private String sku;

    @Column(name = "WarehouseId", nullable = false)
    private Integer warehouseId;

    @Column(name = "OnHand")
    private int onHand;

    @Column(name = "Reserved")
    private int reserved;

    public int available() {
        return onHand - reserved;
    }
}
