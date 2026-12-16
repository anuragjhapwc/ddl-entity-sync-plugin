using System;
using System.ComponentModel.DataAnnotations.Schema;

namespace App.Entities
{
    [Table("Orders", Schema = "dbo")]
    public class DboOrder
    {
        public int Id { get; set; }
        public DateTime OrderDate { get; set; }
    }

    [Table("Orders", Schema = "sales")]
    public class SalesOrder
    {
        public int Id { get; set; }
        public decimal TotalAmount { get; set; }
    }
}
